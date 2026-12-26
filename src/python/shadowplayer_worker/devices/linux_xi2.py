"""Canvas-scoped Linux XI2 pointer input. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

import math
import os
import select
import sys

from .input_devices import SOURCE_STYLUS, SOURCE_TOUCHSCREEN, PointerInput, validate_sources
from .linux_x11 import APPLICATION_WINDOW_CLASSES


_CANVAS_SIZE = (480, 300)
_MAX_PARENT_DEPTH = 32
_XI_SLAVE_POINTER = 3
_XI_FLOATING_SLAVE = 5


def _device_source(name, selected_sources):
    """Classify only unambiguous XI device names; never treat mouse as pen."""
    if isinstance(name, bytes):
        try:
            name = name.decode("utf-8", "strict")
        except UnicodeError:
            return None
    if not isinstance(name, str) or not name.strip():
        return None
    tokens = frozenset(
        token for token in "".join(
            character.lower() if character.isalnum() else " " for character in name
        ).split()
    )
    if "touchpad" in tokens or "mouse" in tokens:
        return None
    is_pen = bool(tokens.intersection(("pen", "stylus")))
    is_touch = bool(tokens.intersection(("touch", "touchscreen")))
    if is_pen == is_touch:
        return None
    source = SOURCE_STYLUS if is_pen else SOURCE_TOUCHSCREEN
    return source if source in selected_sources else None


def _resource_id(value):
    value = getattr(value, "id", value)
    return value if type(value) is int and value > 0 else None


def _validated_canvas_window(display, X, Xatom, expected_root_xid, canvas_xid,
                             expected_size):
    """Require one viewable 480x300 child canvas under the registered Tk root."""
    if (type(expected_root_xid) is not int or expected_root_xid <= 0
            or type(canvas_xid) is not int or canvas_xid <= 0
            or canvas_xid == expected_root_xid
            or type(expected_size) is not tuple or expected_size != _CANVAS_SIZE):
        raise ValueError("A fixed registered ShadowPlayer canvas is required")
    canvas = display.create_resource_object("window", canvas_xid)
    canvas_attributes = canvas.get_attributes()
    if canvas_attributes.map_state != X.IsViewable:
        raise OSError("The registered application canvas is not viewable")
    geometry = canvas.get_geometry()
    if (type(geometry.width) is not int or type(geometry.height) is not int
            or (geometry.width, geometry.height) != _CANVAS_SIZE):
        raise OSError("The registered application canvas size changed")

    path = [canvas_xid]
    windows = {canvas_xid: canvas}
    current = canvas
    for _depth in range(_MAX_PARENT_DEPTH):
        tree = current.query_tree()
        parent_id = _resource_id(tree.parent)
        if parent_id is None:
            raise OSError("The application canvas parent chain is invalid")
        if parent_id == path[-1]:
            break
        if parent_id in path:
            raise OSError("The application canvas parent chain contains a cycle")
        path.append(parent_id)
        current = display.create_resource_object("window", parent_id)
        windows[parent_id] = current
    else:
        raise OSError("The application canvas parent chain exceeded its bound")
    if expected_root_xid not in path[1:]:
        raise OSError("The canvas is not below the Tk root supplied by the application")

    atom = display.intern_atom("_NET_WM_PID", only_if_exists=True)
    if not atom:
        raise OSError("The registered Tk root has no _NET_WM_PID property")
    matching_roots = []
    for window_id in path[1:]:
        window = windows[window_id]
        classes = window.get_wm_class()
        if not isinstance(classes, (tuple, list)) or len(classes) != 2:
            continue
        class_name = classes[1]
        if isinstance(class_name, bytes):
            try:
                class_name = class_name.decode("utf-8", "strict")
            except UnicodeError:
                continue
        if type(class_name) is not str or class_name not in APPLICATION_WINDOW_CLASSES:
            continue
        prop = window.get_full_property(atom, Xatom.CARDINAL)
        values = getattr(prop, "value", None)
        if (prop is None or getattr(prop, "property_type", None) != Xatom.CARDINAL
                or getattr(prop, "format", None) != 32 or values is None
                or len(values) != 1):
            continue
        try:
            process_id = int(values[0])
        except (TypeError, ValueError, OverflowError):
            continue
        attributes = window.get_attributes()
        if process_id == os.getpid() and attributes.map_state == X.IsViewable:
            matching_roots.append(window_id)
    if len(matching_roots) != 1:
        raise OSError("The canvas has no unique registered ShadowPlayer root")
    return canvas


def _event_coordinates(event, width, height):
    try:
        x = float(event.event_x)
        y = float(event.event_y)
    except (AttributeError, TypeError, ValueError, OverflowError) as error:
        raise ValueError("XI2 canvas coordinates are invalid") from error
    if (not math.isfinite(x) or not math.isfinite(y)
            or not 0 <= x < width or not 0 <= y < height):
        raise ValueError("XI2 canvas coordinates are outside the owned canvas")
    return x, y


def _decode_xi2_pointer_event(event, device_sources, active_stylus, width, height,
                              xinput):
    """Decode one XI2 device event into an in-canvas typed pointer sample."""
    source_id = getattr(event, "sourceid", None)
    source = device_sources.get(source_id)
    event_type = getattr(event, "evtype", None)
    detail = getattr(event, "detail", None)
    if (type(source_id) is not int or source_id <= 0 or source is None
            or type(event_type) is not int or type(detail) is not int):
        return None
    event_id = _resource_id(getattr(event, "event", None))
    if event_id is None:
        return None
    try:
        x, y = _event_coordinates(event, width, height)
    except ValueError:
        return None

    if source == SOURCE_TOUCHSCREEN:
        phases = {
            xinput.XI_TouchBegin: ("down", True),
            xinput.XI_TouchUpdate: ("update", True),
            xinput.XI_TouchEnd: ("up", False),
        }
        phase_state = phases.get(event_type)
        if phase_state is None:
            return None
        phase, contact = phase_state
        pointer_id = (source_id << 32) | (detail & 0xFFFFFFFF)
        return PointerInput("touch", pointer_id, x, y, contact, phase=phase)

    if source != SOURCE_STYLUS or detail != 1:
        return None
    pointer_id = source_id
    if event_type == xinput.XI_ButtonPress:
        active_stylus.add(pointer_id)
        return PointerInput("pen", pointer_id, x, y, True, phase="down")
    if event_type == xinput.XI_ButtonRelease:
        if pointer_id not in active_stylus:
            return None
        active_stylus.discard(pointer_id)
        return PointerInput("pen", pointer_id, x, y, False, phase="up")
    if event_type == xinput.XI_Motion and pointer_id in active_stylus:
        return PointerInput("pen", pointer_id, x, y, True, phase="update")
    if event_type == xinput.XI_Leave and pointer_id in active_stylus:
        active_stylus.discard(pointer_id)
        return PointerInput("pen", pointer_id, x, y, False, phase="leave")
    return None


class LinuxXI2CanvasApi:
    """Create XI2 readers only for an App-registered Tk root and its canvas."""

    def __init__(self, *, expected_root_xid: int) -> None:
        if type(expected_root_xid) is not int or expected_root_xid <= 0:
            raise ValueError("The registered Tk root XID is invalid")
        self._expected_root_xid = expected_root_xid

    def open_canvas_pointer_stream(self, canvas_xid: int, selected_sources):
        selected = validate_sources(selected_sources)
        selected = selected.intersection((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        if not selected:
            raise ValueError("XI2 is limited to touchscreen and stylus sources")
        if sys.platform != "linux":
            raise OSError("Linux XI2 input is unavailable on this platform")
        return _LinuxXI2CanvasStream(
            self._expected_root_xid, canvas_xid, frozenset(selected),
        )


class _LinuxXI2CanvasStream:
    """Own one lazy XInput2 connection on the bridge reader thread."""

    def __init__(self, expected_root_xid, canvas_xid, selected_sources) -> None:
        self._display = None
        self._expected_root_xid = expected_root_xid
        self._canvas_xid = canvas_xid
        self._selected_sources = selected_sources
        self._active_stylus = set()
        self._device_sources = {}
        self._size = _CANVAS_SIZE
        try:
            from Xlib import X, display
            from Xlib.ext import xinput
            from Xlib import Xatom

            self._X = X
            self._Xatom = Xatom
            self._xinput = xinput
            self._display = display.Display()
            xinput.init(self._display)
            version = self._display.xinput_query_version(2, 0)
            if int(getattr(version, "major_version", 0)) < 2:
                raise OSError("XInput2 version 2.0 is unavailable")
            self._canvas = _validated_canvas_window(
                self._display, X, Xatom, expected_root_xid,
                canvas_xid, self._size,
            )
            self._discover_devices()
            event_masks = []
            for device_id, source in sorted(self._device_sources.items()):
                event_types = (
                    (xinput.XI_TouchBegin, xinput.XI_TouchUpdate, xinput.XI_TouchEnd)
                    if source == SOURCE_TOUCHSCREEN else
                    (xinput.XI_ButtonPress, xinput.XI_ButtonRelease,
                     xinput.XI_Motion, xinput.XI_Leave)
                )
                event_masks.append(
                    xinput.EventMask(deviceid=device_id, mask=event_types),
                )
            self._canvas.xinput_select_events(event_masks)
            self._display.flush()
        except Exception:
            self.close()
            raise

    def _discover_devices(self):
        response = self._display.xinput_query_device(self._xinput.AllDevices)
        devices = getattr(response, "devices", None)
        if not isinstance(devices, (tuple, list)):
            raise OSError("XI2 device information is unavailable")
        for device in devices:
            device_id = getattr(device, "deviceid", None)
            device_use = getattr(device, "use", None)
            source = _device_source(getattr(device, "name", None), self._selected_sources)
            if (type(device_id) is int and device_id > 0
                    and device_use in (_XI_SLAVE_POINTER, _XI_FLOATING_SLAVE)
                    and source is not None):
                self._device_sources[device_id] = source
        if not self._device_sources:
            raise OSError("No selected touchscreen or stylus is available to XI2")

    def read(self, timeout: float):
        if self._display is None:
            raise OSError("XI2 canvas stream is closed")
        if (type(timeout) not in (int, float) or not math.isfinite(float(timeout))
                or not 0 <= timeout <= 0.25):
            raise ValueError("XI2 read timeout is invalid")
        _validated_canvas_window(
            self._display, self._X, self._Xatom, self._expected_root_xid, self._canvas_xid,
            self._size,
        )
        if self._display.pending_events() == 0:
            ready, _writable, _exceptional = select.select(
                [self._display.fileno()], [], [], float(timeout),
            )
            if not ready:
                return None
        event = self._display.next_event()
        if (getattr(event, "type", None) != self._X.GenericEvent
                or getattr(event, "evtype", None) is None
                or _resource_id(getattr(event, "event", None)) != self._canvas_xid):
            return None
        return _decode_xi2_pointer_event(
            event, self._device_sources, self._active_stylus,
            self._size[0], self._size[1], self._xinput,
        )

    def close(self) -> None:
        display = self._display
        self._display = None
        self._active_stylus.clear()
        self._device_sources.clear()
        if display is not None:
            try:
                display.close()
            except Exception:
                pass


# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04

# Signature: OpenAI-Codex_DualFix03_SC01
