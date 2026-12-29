"""Explicit, local-only window monitoring for the native engine.

OpenAI-Codex_Monitor, OpenAI-Codex_VisualStill, OpenAI-Codex_FrameEmitter
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import sys
from threading import RLock, Timer
from time import monotonic


_MAX_SOURCES = 128
_MAX_MASKS = 64
_MAX_SIDE = 8192
_MAX_PIXELS = 16_000_000
_MAX_FRAME = (1 << 53) - 1
_STILL_SECONDS = 10.0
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


# OpenAI-Codex_MonitorIdentityAP: Bind a list entry to the complete validated
# window snapshot without exposing native identifiers in the wire response.
def _scope_id(target) -> str:
    from shadowplayer_worker.app.scope_preview import Target
    from shadowplayer_worker.devices.window_geometry import (
        MonitorGeometry, WindowGeometry, same_window_geometry,
    )

    try:
        if type(target) is not Target:
            raise ValueError
        if any(type(v) is not int or not 0 < v <= (1 << 64) - 1
               for v in (target.handle, target.pid, target.thread)):
            raise ValueError
        if any(type(v) is not str or not 0 < len(v) <= 512 or not v.isprintable()
               for v in (target.title, target.kind)):
            raise ValueError
        size = _size(target)
        g = target.geometry
        if (type(g) is not WindowGeometry or type(g.topology) is not tuple
                or not 1 <= len(g.topology) <= 64
                or any(type(m) is not MonitorGeometry for m in g.topology)
                or same_window_geometry(g, g) is not True or g.client_size != size):
            raise ValueError
        # Only fixed numeric fields of the validated geometry are encoded.
        if (type(g.dpi) is not int or not 0 < g.dpi <= (1 << 32) - 1
                or type(g.monitor_handle) is not int or not 0 < g.monitor_handle <= (1 << 64) - 1
                or any(type(m.handle) is not int or not 0 < m.handle <= (1 << 64) - 1
                       for m in g.topology)):
            raise ValueError
        snapshot = ["shadowplayer-monitor-scope/1", target.handle, target.pid, target.thread,
                    target.title, target.kind, size, g.client_size, g.client_origin,
                    g.client_end, g.dpi, g.monitor_handle, g.monitor_bounds,
                    [(m.handle, m.bounds, m.primary) for m in g.topology]]
        data = json.dumps(snapshot, ensure_ascii=True, separators=(",", ":"),
                          allow_nan=False).encode("ascii")
        if len(data) > 16384:
            raise ValueError
        return hashlib.sha256(data).hexdigest()
    except (AttributeError, TypeError, ValueError, OverflowError):
        raise MonitorError("source_changed") from None

@dataclass(frozen=True)
class _Authorization:
    target: object
    foreground: object
    rect: tuple[int, int, int, int] | None
    masks: tuple[tuple[int, int, int, int], ...]
    width: int
    height: int
    name: str


@dataclass(frozen=True)
class _Still:
    authorization: _Authorization
    frame: int
    image: object
    masks: tuple
    deadline: float


def _project_masks(masks, width, height, out_width, out_height):
    """Project exclusions outward into the displayed half-open pixel grid."""
    return tuple((left * out_width // width, top * out_height // height,
                  (right * out_width + width - 1) // width,
                  (bottom * out_height + height - 1) // height)
                 for left, top, right, bottom in masks)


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


def _encode_frame(frame, masks, width: int, height: int, *, raw=False) -> dict:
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
        for x1, y1, x2, y2 in _project_masks(masks, width, height, out_width, out_height):
            draw.rectangle((x1, y1, x2 - 1, y2 - 1), fill=(0, 0, 0))
        pixels = rgb.tobytes()
        return {"width": out_width, "height": out_height, "rgb": pixels if raw else pixels.hex()}
    finally:
        rgb.close()


def _close_backend(backend):
    close = getattr(backend, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


class NativeMonitor:
    """Serialize explicit requests; no polling, UI, persistence, or desktop capture.

    The caller must frame and validate JSON before calling handle. Map MonitorError
    to its code only. Rectangles in masks are relative to the authorized region.
    """

    def __init__(self, *, backend_factory=None, clock=None, timer_factory=None):
        self._factory = _new_backend if backend_factory is None else backend_factory
        self._lock = RLock()
        self._backend = None
        self._targets = ()
        self._scope_ids = None
        self._authorization = None
        self._frame = 0
        self._clock = monotonic if clock is None else clock
        self._timer_factory = Timer if timer_factory is None else timer_factory
        self._still = None
        self._still_timer = None
        self._closed = False

    def _clear_still(self, expected=None):
        # A cancelled timer may still run; it must never release a newer frame.
        if expected is not None and self._still is not expected:
            return
        still, self._still = self._still, None
        timer, self._still_timer = self._still_timer, None
        try:
            if timer is not None:
                timer.cancel()
        finally:
            if still is not None:
                still.image.close()

    def _expire_still(self, still):
        with self._lock:
            self._clear_still(still)

    def _remember_still(self, auth, result, started):
        from PIL import Image

        deadline = started + _STILL_SECONDS
        if self._clock() >= deadline:
            return
        width, height = result["width"], result["height"]
        masks = _project_masks(auth.masks, auth.width, auth.height, width, height)
        # Decode only the already masked, bounded display pixels.
        image = Image.frombytes("RGB", (width, height), bytes.fromhex(result["rgb"]))
        still = _Still(auth, result["frame"], image, masks, deadline)
        self._still = still
        try:
            timer = self._timer_factory(max(0.0, deadline - self._clock()),
                                        lambda: self._expire_still(still))
            timer.daemon = True
            self._still_timer = timer
            timer.start()
        except BaseException:
            self._clear_still(still)
            raise

    def _drop(self):
        try:
            self._clear_still()
        finally:
            self._authorization = None
            self._targets = ()
            self._scope_ids = None
            # Frame IDs remain monotonic across authorizations in this engine.
            backend, self._backend = self._backend, None
            _close_backend(backend)

    def close(self) -> None:
        """Revoke access and release the backend. A closed monitor cannot reopen."""
        with self._lock:
            self._closed = True
            self._drop()

    def _sources(self, *, scoped=False) -> dict:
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
        if scoped:
            entries = []
            for name, target in candidates:
                try:
                    scope_id = _scope_id(target)
                except MonitorError:
                    continue
                entries.append((name, target, scope_id))
                if len(entries) == _MAX_SOURCES:
                    break
            self._targets = tuple((name, target) for name, target, _ in entries)
            self._scope_ids = tuple(scope_id for _, _, scope_id in entries)
            return {"sources": [name for name, _ in self._targets],
                    "scope_ids": list(self._scope_ids)}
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
        self._clear_still()
        self._authorization = None
        required = {"index", "region", "masks", "confirmed"}
        if self._scope_ids is not None:
            required.add("scope_id")
        if (set(params) != required
                or params["confirmed"] is not True
                or type(params["index"]) is not int
                or not 0 <= params["index"] < len(self._targets)
                or type(params["masks"]) is not list or len(params["masks"]) > _MAX_MASKS):
            raise MonitorError("invalid_request")
        name, target = self._targets[params["index"]]
        if self._scope_ids is not None:
            scope_id = params["scope_id"]
            if (type(scope_id) is not str or len(scope_id) != 64
                    or any(c not in "0123456789abcdef" for c in scope_id)):
                raise MonitorError("invalid_request")
            if scope_id != self._scope_ids[params["index"]] or _scope_id(target) != scope_id:
                raise MonitorError("source_changed")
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
        result = {"name": name, "width": width, "height": height}
        if self._scope_ids is not None:
            result["scope_id"] = scope_id
        return result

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

    def _read_frame(self, *, retain=False, raw=False) -> dict:
        self._clear_still()
        auth = self._authorization
        if auth is None:
            raise MonitorError("not_authorized")
        if self._frame >= _MAX_FRAME:
            raise MonitorError("limit_exceeded")
        self._check(auth.target, auth.foreground)
        self._check_uncovered(auth.target, auth.rect, auth.masks)
        frame = None
        try:
            started = self._clock() if retain else None
            frame = _capture_masked(self._backend, auth.target, auth.rect, auth.masks)
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
            result = (_encode_frame(frame, auth.masks, auth.width, auth.height, raw=True) if raw
                      else _encode_frame(frame, auth.masks, auth.width, auth.height))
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
        if retain:
            self._remember_still(auth, result, started)
        return result

    # OpenAI-Codex_DirectionCapture: consume the displayed still before dispatch.
    def _direction(self, params) -> dict:
        still, auth, backend = self._still, self._authorization, self._backend
        detached = dispatch_started = False
        try:
            if (type(params) is not dict
                    or set(params) != {"frame", "width", "height", "direction", "confirmed"}
                    or params["confirmed"] is not True
                    or any(type(params[key]) is not int or params[key] <= 0
                           for key in ("frame", "width", "height"))
                    or type(params["direction"]) is not str
                    or params["direction"] not in ("left", "right", "up", "down")
                    or still is None or auth is None or backend is None
                    or still.authorization is not auth):
                return {"status": "rejected"}
            if (params["frame"] != still.frame
                    or (params["width"], params["height"]) != still.image.size
                    or self._clock() >= still.deadline):
                return {"status": "rejected"}
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
            if self._clock() >= still.deadline:
                return {"status": "rejected"}
            from shadowplayer_worker.app.native_direction import dispatch_direction

            captured_at = still.deadline - _STILL_SECONDS
            frame_id, direction = still.frame, params["direction"]
            # Keep the verified backend only for this synchronous dispatch. No
            # capture authority or image remains available to subsequent calls.
            self._authorization = None
            self._targets = ()
            self._clear_still(still)
            self._backend = None
            detached = True
            dispatch_started = True
            status = dispatch_direction(
                backend, auth, frame_id=frame_id, captured_at=captured_at,
                direction=direction, clock=self._clock,
            )
            if type(status) is str and status in ("queued", "rejected", "unknown"):
                return {"status": status}
            return {"status": "unknown"}
        except Exception:
            # Once dispatch begins, an exception cannot prove that nothing queued.
            return {"status": "unknown" if dispatch_started else "rejected"}
        finally:
            try:
                self._drop()
            except Exception:
                pass
            finally:
                if detached:
                    _close_backend(backend)

    def _visual_feature(self, params: dict) -> dict:
        still, auth = self._still, self._authorization
        if still is None or auth is None or still.authorization is not auth:
            raise MonitorError("not_authorized")
        try:
            if (set(params) != {"frame", "width", "height", "bounds", "confirmed"}
                    or params["confirmed"] is not True
                    or any(type(params[key]) is not int or params[key] <= 0
                           for key in ("frame", "width", "height"))
                    or type(params["bounds"]) is not list):
                raise MonitorError("invalid_request")
            if (params["frame"] != still.frame or (params["width"], params["height"]) != still.image.size
                    or self._clock() >= still.deadline):
                raise MonitorError("source_changed")
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
            from shadowplayer_worker.teaching.visual_teaching import extract_masked_region_feature
            from shadowplayer_worker.teaching.visual_teaching_session import select_unmasked_visual_region

            try:
                selection = select_unmasked_visual_region(still.image.size, params["bounds"], still.masks)
                crop = still.image.crop(selection.bounds)
                try:
                    feature = extract_masked_region_feature(crop, mask_applied=True)
                finally:
                    crop.close()
            except (ValueError, PermissionError):
                raise MonitorError("invalid_request") from None
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
            if self._clock() >= still.deadline:
                raise MonitorError("source_changed")
            return {"frame": still.frame, "feature": feature.to_dict(),
                    "region": list(selection.normalized_region)}
        finally:
            self._clear_still(still)

    def handle(self, op: str, params: dict) -> dict:
        """Handle one validated local IPC request; errors carry bounded codes only."""
        with self._lock:
            if self._closed:
                if type(op) is str and op == "monitor_direction":
                    return {"status": "rejected"}
                raise MonitorError("closed")
            if type(op) is str and op == "monitor_direction":
                return self._direction(params)
            try:
                if type(op) is not str or type(params) is not dict:
                    raise MonitorError("invalid_request")
                if op == "monitor_sources":
                    if not params:
                        return self._sources()
                    if set(params) == {"scope_ids"} and params["scope_ids"] is True:
                        return self._sources(scoped=True)
                if op == "monitor_authorize":
                    return self._authorize(params)
                if op == "monitor_frame" and not params:
                    return self._read_frame()
                if op == "monitor_frame_rgb" and not params:
                    return self._read_frame(raw=True)
                if op == "monitor_still" and not params:
                    return self._read_frame(retain=True)
                if op == "monitor_visual_feature":
                    return self._visual_feature(params)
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
