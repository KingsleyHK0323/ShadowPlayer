"""Canvas-scoped Linux XI2 pointer input. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

import math
import os
import select
import sys
from dataclasses import dataclass
from time import monotonic

from .input_devices import SOURCE_STYLUS, SOURCE_TOUCHSCREEN, PointerInput, validate_sources
from .linux_x11 import APPLICATION_WINDOW_CLASSES


_CANVAS_SIZE = (480, 300)
_MAX_PARENT_DEPTH = 32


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

    if getattr(canvas_attributes, "override_redirect", False):
        raise OSError("The application canvas is not a managed child")
    root_id = _resource_id(display.screen().root)
    if root_id is None or canvas_xid == root_id:
        raise OSError("The X11 root identity is unavailable")
    path = [canvas_xid]
    windows = {canvas_xid: canvas}
    current = canvas
    for _depth in range(_MAX_PARENT_DEPTH):
        if path[-1] == root_id:
            break
        parent_id = _resource_id(current.query_tree().parent)
        if parent_id is None or parent_id in path:
            raise OSError("The application canvas parent chain is invalid")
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
    for window_id in path[path.index(expected_root_xid): -1]:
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
        if (process_id == os.getpid() and attributes.map_state == X.IsViewable
                and not getattr(attributes, "override_redirect", False)):
            matching_roots.append(window_id)
    if len(matching_roots) != 1:
        raise OSError("The canvas has no unique registered ShadowPlayer root")
    return canvas


_TOUCH_BEGIN, _TOUCH_UPDATE, _TOUCH_END = 18, 19, 20
_GENERIC_EVENT = 35
_POINTER_EMULATED = 1 << 16
_TOUCH_PENDING_END = 1 << 16
_MAX_ACTIVE_TOUCHES = 256
# Keep a full stream revocation within the bridge's atomic cancellation contract.
_MAX_ACTIVE_CONTACTS = 512
_CONTACT_RECHECK_SECONDS = 0.25


@dataclass(frozen=True)
class XI2DeviceLost:
    """Retire the contacts of one previously bound device in the current stream."""

    source: str
    device_id: int


class NoSelectedXI2Device(OSError):
    """No enabled device matches the explicitly selected source categories."""


def _negotiate_xi2(display, xinput, *, require_touch):
    """Negotiate on this connection without reinitializing Xlib extensions."""
    if not display.has_extension(xinput.extname):
        raise OSError("XInput2 is unavailable")
    opcode = display.display.get_extension_major(xinput.extname)
    if type(opcode) is not int or not 128 <= opcode <= 255:
        raise OSError("XInput2 extension identity is unavailable")
    version = xinput.XIQueryVersion(
        display=display.display, opcode=opcode, major_version=2, minor_version=2,
    )
    major = getattr(version, "major_version", None)
    minor = getattr(version, "minor_version", None)
    if (type(major) is not int or type(minor) is not int or major != 2
            or minor < (2 if require_touch else 0)):
        raise OSError("The required XInput2 version is unavailable")
    if not callable(getattr(display, "ge_add_event_data", None)):
        raise OSError("XInput2 generic events are unavailable")
    return opcode, (major, minor)


def _leave_event_data(xinput):
    # XILeave uses XIEnterEvent layout, which differs from XIDeviceEvent.
    from Xlib.protocol import rq

    return rq.Struct(
        xinput.DEVICEID("deviceid"), rq.Card32("time"),
        xinput.DEVICEID("sourceid"), rq.Card8("mode"), rq.Card8("detail"),
        rq.Window("root"), rq.Window("event"), rq.Window("child"),
        xinput.FP1616("root_x"), xinput.FP1616("root_y"),
        xinput.FP1616("event_x"), xinput.FP1616("event_y"),
        rq.Bool("same_screen"), rq.Bool("focus"), rq.Card16("buttons_len"),
        rq.Object("mods", xinput.ModifierInfo), rq.Object("groups", xinput.GroupInfo),
    )


def _register_xi2_events(display, xinput, opcode):
    for event_type in (xinput.ButtonPress, xinput.ButtonRelease, xinput.Motion,
                       _TOUCH_BEGIN, _TOUCH_UPDATE, _TOUCH_END):
        display.ge_add_event_data(opcode, event_type, xinput.DeviceEventData)
    display.ge_add_event_data(opcode, xinput.Leave, _leave_event_data(xinput))


def _selected_xi2_devices(devices, selected_sources, xinput):
    """Bind enabled physical sources to their current permitted device IDs."""
    if not isinstance(devices, (tuple, list)) or len(devices) > 4096:
        raise OSError("XI2 device information is unavailable")
    by_id = {}
    for device in devices:
        device_id = getattr(device, "deviceid", None)
        use = getattr(device, "use", None)
        attachment = getattr(device, "attachment", None)
        enabled = getattr(device, "enabled", None)
        if (type(device_id) is not int or not 1 < device_id <= 0xFFFF or device_id in by_id
                or type(use) is not int or not 1 <= use <= 5
                or type(attachment) is not int or not 0 <= attachment <= 0xFFFF
                or type(enabled) not in (bool, int) or enabled not in (0, 1)
                or type(getattr(device, "name", None)) not in (str, bytes)):
            raise OSError("XI2 device identity is invalid")
        by_id[device_id] = device
    bindings = {}
    for device_id, device in by_id.items():
        if not device.enabled or device.use not in (xinput.SlavePointer, xinput.FloatingSlave):
            continue
        source = _device_source(getattr(device, "name", None), selected_sources)
        if source is None:
            continue
        allowed = {device_id}
        if device.use == xinput.SlavePointer:
            attachment = device.attachment
            master = by_id.get(attachment)
            if master is None or master.use != xinput.MasterPointer or not master.enabled:
                continue
            allowed.add(attachment)
        bindings[device_id] = (source, frozenset(allowed))
    return bindings


def _device_fingerprint(device):
    return tuple(getattr(device, field, None) for field in ("name", "use", "attachment"))


def _event_coordinates(event, width, height):
    x, y = getattr(event, "event_x", None), getattr(event, "event_y", None)
    if (type(x) not in (int, float) or type(y) not in (int, float)
            or not math.isfinite(x) or not math.isfinite(y)
            or not 0 <= x < width or not 0 <= y < height):
        raise ValueError("XI2 canvas coordinates are outside the owned canvas")
    return float(x), float(y)


def _decode_xi2_pointer_event(envelope, bindings, active_stylus, active_touches,
                              width, height, xinput, *, opcode, canvas_xid):
    """Decode only a server event for the exact selected canvas and device."""
    if (getattr(envelope, "type", None) != _GENERIC_EVENT
            or getattr(envelope, "send_event", True)
            or getattr(envelope, "extension", None) != opcode):
        return None
    event_type = getattr(envelope, "evtype", None)
    event = getattr(envelope, "data", None)
    source_id = getattr(event, "sourceid", None)
    device_id = getattr(event, "deviceid", None)
    if (type(event_type) is not int or type(source_id) is not int
            or type(device_id) is not int or source_id not in bindings
            or _resource_id(getattr(event, "event", None)) != canvas_xid):
        return None
    source, allowed_ids = bindings[source_id]
    if device_id not in allowed_ids:
        return None
    detail = getattr(event, "detail", None)
    if type(detail) is not int or not 0 <= detail <= 0xFFFFFFFF:
        return None
    try:
        x, y = _event_coordinates(event, width, height)
    except ValueError:
        if source == SOURCE_STYLUS and source_id in active_stylus:
            raise OSError("The XI2 stylus left the verified canvas") from None
        if source == SOURCE_TOUCHSCREEN and (source_id, detail) in active_touches:
            raise OSError("The XI2 touch left the verified canvas") from None
        return None

    if source == SOURCE_TOUCHSCREEN:
        phases = {_TOUCH_BEGIN: "down", _TOUCH_UPDATE: "update", _TOUCH_END: "up"}
        phase = phases.get(event_type)
        key = (source_id, detail)
        if phase is None:
            return None
        flags = getattr(event, "flags", None)
        if type(flags) is not int:
            raise OSError("XI2 touch flags are invalid")
        if phase == "down":
            if (key in active_touches or len(active_touches) >= _MAX_ACTIVE_TOUCHES
                    or len(active_touches) + len(active_stylus) >= _MAX_ACTIVE_CONTACTS):
                return None
            active_touches.add(key)
        elif key not in active_touches:
            return None
        if phase == "up" or flags & _TOUCH_PENDING_END:
            active_touches.discard(key)
            phase = "up" if phase == "up" else "cancel"
        return PointerInput("touch", (source_id << 32) | detail, x, y,
                            phase in ("down", "update"), phase=phase)

    if source != SOURCE_STYLUS:
        return None
    if event_type == xinput.Leave:
        if getattr(event, "mode", None) != 0 or source_id not in active_stylus:
            return None
        active_stylus.discard(source_id)
        return PointerInput("pen", source_id, x, y, False, phase="leave")
    flags = getattr(event, "flags", None)
    if type(flags) is not int or flags & _POINTER_EMULATED:
        return None
    if event_type == xinput.ButtonPress and detail == 1:
        if (source_id in active_stylus
                or len(active_touches) + len(active_stylus) >= _MAX_ACTIVE_CONTACTS):
            return None
        active_stylus.add(source_id)
        return PointerInput("pen", source_id, x, y, True, phase="down")
    if event_type == xinput.ButtonRelease and detail == 1 and source_id in active_stylus:
        active_stylus.discard(source_id)
        return PointerInput("pen", source_id, x, y, False, phase="up")
    if event_type == xinput.Motion and detail == 0 and source_id in active_stylus:
        return PointerInput("pen", source_id, x, y, True, phase="update")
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
        self._active_touches = set()
        self._bindings = {}
        self._device_identities = {}
        self._contact_checks = {}
        self._errors = []
        self._size = _CANVAS_SIZE
        try:
            from Xlib import X, Xatom, display, error
            from Xlib.ext import xinput

            self._X, self._Xatom, self._xinput = X, Xatom, xinput
            self._query_error = error.XError
            self._display = display.Display()
            self._display.set_error_handler(lambda _error, _request: self._errors.append(True))
            self._opcode, _version = _negotiate_xi2(
                self._display, xinput, require_touch=SOURCE_TOUCHSCREEN in selected_sources,
            )
            _register_xi2_events(self._display, xinput, self._opcode)
            self._canvas = _validated_canvas_window(
                self._display, X, Xatom, expected_root_xid, canvas_xid, self._size,
            )
            response = self._display.xinput_query_device(xinput.AllDevices)
            devices = getattr(response, "devices", None)
            if not isinstance(devices, (tuple, list)) or not devices:
                raise OSError("XI2 device information is unavailable")
            self._bindings = _selected_xi2_devices(devices, selected_sources, xinput)
            bound_ids = {device_id for _source, allowed in self._bindings.values() for device_id in allowed}
            self._device_identities = {
                device.deviceid: _device_fingerprint(device)
                for device in devices if device.deviceid in bound_ids
            }
            self._display.sync()
            if self._errors:
                raise OSError("XI2 canvas discovery failed")
            if not self._bindings:
                raise NoSelectedXI2Device("No selected touchscreen or stylus is available to XI2")
            masks = []
            for device_id, (source, _allowed) in sorted(self._bindings.items()):
                event_types = ((_TOUCH_BEGIN, _TOUCH_UPDATE, _TOUCH_END)
                               if source == SOURCE_TOUCHSCREEN else
                               (xinput.ButtonPress, xinput.ButtonRelease,
                                xinput.Motion, xinput.Leave))
                masks.append((device_id, sum(1 << event_type for event_type in event_types)))
            self._canvas.xinput_select_events(masks)
            self._display.sync()
            if self._errors:
                raise OSError("XI2 canvas event selection failed")
            self._subscribed_sources = frozenset(source for source, _allowed in self._bindings.values())
        except Exception:
            self.close()
            raise

    @property
    def subscribed_sources(self) -> frozenset[str]:
        """Return source groups verified and subscribed when this stream opened."""
        return self._subscribed_sources

    def _query_bound_device(self, device_id):
        try:
            response = self._display.xinput_query_device(device_id)
        except self._query_error:
            if self._errors:
                raise OSError("XI2 canvas connection failed") from None
            return None
        if self._errors:
            raise OSError("XI2 canvas connection failed")
        devices = getattr(response, "devices", None)
        if (not isinstance(devices, (tuple, list)) or len(devices) != 1
                or getattr(devices[0], "deviceid", None) != device_id
                or _device_fingerprint(devices[0]) != self._device_identities[device_id]):
            return None
        return devices[0]

    def _bound_device_is_current(self, source_id):
        device = self._query_bound_device(source_id)
        if device is None:
            return False
        binding = self._bindings[source_id]
        devices = [device]
        if device.use == self._xinput.SlavePointer:
            master_id = device.attachment
            if type(master_id) is not int or master_id == source_id or master_id not in binding[1]:
                return False
            master = self._query_bound_device(master_id)
            if master is None:
                return False
            devices.append(master)
        return _selected_xi2_devices(devices, self._selected_sources, self._xinput).get(source_id) == binding

    def _retire_device(self, source_id):
        source, _allowed = self._bindings.pop(source_id)
        self._contact_checks.pop(source_id, None)
        self._active_stylus.discard(source_id)
        lost_touches = {key for key in self._active_touches if key[0] == source_id}
        self._active_touches.difference_update(lost_touches)
        return XI2DeviceLost("touch" if source == SOURCE_TOUCHSCREEN else "pen", source_id)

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
        if self._errors:
            raise OSError("XI2 canvas connection failed")
        # OpenAI-Codex_SourceCode03: at most one idle identity check per read.
        # Only held, already-bound contacts are eligible, even during a quiet stream.
        now = monotonic()
        next_source = min(self._contact_checks, key=self._contact_checks.__getitem__, default=None)
        if next_source is not None and self._contact_checks[next_source] <= now:
            if not self._bound_device_is_current(next_source):
                return self._retire_device(next_source)
            self._contact_checks[next_source] = monotonic() + _CONTACT_RECHECK_SECONDS
        if self._display.pending_events() == 0:
            now = monotonic()
            deadline = min(self._contact_checks.values(), default=now + timeout)
            wait = min(float(timeout), max(0.0, deadline - now))
            ready, _writable, _exceptional = select.select(
                [self._display.fileno()], [], [], wait,
            )
            if not ready:
                return None
        envelope = self._display.next_event()
        if (getattr(envelope, "type", None) != _GENERIC_EVENT
                or getattr(envelope, "extension", None) != self._opcode
                or getattr(envelope, "send_event", True)):
            return None
        data = getattr(envelope, "data", None)
        source_id = getattr(data, "sourceid", None)
        if (type(source_id) is not int or source_id not in self._bindings
                or _resource_id(getattr(data, "event", None)) != self._canvas_xid):
            return None
        device_id = getattr(data, "deviceid", None)
        if type(device_id) is not int or device_id not in self._bindings[source_id][1]:
            return None
        if not self._bound_device_is_current(source_id):
            return self._retire_device(source_id)
        event = _decode_xi2_pointer_event(
            envelope, self._bindings, self._active_stylus, self._active_touches,
            self._size[0], self._size[1], self._xinput,
            opcode=self._opcode, canvas_xid=self._canvas_xid,
        )
        if source_id in self._active_stylus or any(key[0] == source_id for key in self._active_touches):
            self._contact_checks[source_id] = monotonic() + _CONTACT_RECHECK_SECONDS
        else:
            self._contact_checks.pop(source_id, None)
        return event

    def close(self) -> None:
        display = self._display
        self._display = None
        self._active_stylus.clear()
        self._active_touches.clear()
        self._bindings.clear()
        self._device_identities.clear()
        self._contact_checks.clear()
        self._errors.clear()
        if display is not None:
            try:
                display.close()
            except Exception:
                pass


# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04

# Signature: OpenAI-Codex_DualFix03_SC01
# Signature: OpenAI-Codex_DualFix05_SC04XI2
