"""Canvas-scoped Linux joystick and XI2 input adapters. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

import os
import select
import stat
import struct
import sys
from threading import Event, Lock, Thread

from .input_devices import (
    JOYSTICK_SOURCES, MAX_WINMM_SLOTS, POV_CENTERED, SOURCE_SHARED_POINTER,
    SOURCE_STYLUS, SOURCE_TOUCHSCREEN, JoystickReading, PointerInput,
    validate_sources,
)


_JSIOCGAXES = 0x80016A11
_JSIOCGBUTTONS = 0x80016A12
_JSIOCGAXMAP = 0x80406A32
_JS_EVENT_BUTTON = 0x01
_JS_EVENT_AXIS = 0x02
_JS_EVENT_INIT = 0x80
_MAX_LINUX_AXES = 64
_MAX_LINUX_BUTTONS = 256
_MAX_EVENTS_PER_POLL = 256
_MAX_POINTER_EVENTS = 256
_ABS_AXIS_TO_SLOT = {0x00: 0, 0x01: 1, 0x02: 2, 0x03: 3, 0x04: 4, 0x05: 5}
_ABS_HAT0X = 0x10
_ABS_HAT0Y = 0x11
_POINTER_SOURCE_GROUP = {
    "mouse": SOURCE_SHARED_POINTER,
    "touchpad": SOURCE_SHARED_POINTER,
    "touch": SOURCE_TOUCHSCREEN,
    "pen": SOURCE_STYLUS,
}


def _linux_axis_to_winmm(value: int) -> int:
    """Map signed Linux joystick values to the shared WinMM calibration scale."""
    if type(value) is not int or not -32768 <= value <= 32767:
        raise ValueError("Linux joystick axis value is invalid")
    if value < 0:
        return ((value + 32768) * 32767 + 16384) // 32768
    return 32767 + (value * 32768 + 16383) // 32767


def _hat_to_pov(x: int, y: int) -> int:
    """Map one observed Linux hat position to the shared hundredths-degree POV."""
    if any(type(value) is not int or value not in (-1, 0, 1) for value in (x, y)):
        raise ValueError("Linux joystick hat position is invalid")
    return {
        (0, -1): 0,
        (1, -1): 4500,
        (1, 0): 9000,
        (1, 1): 13500,
        (0, 1): 18000,
        (-1, 1): 22500,
        (-1, 0): 27000,
        (-1, -1): 31500,
        (0, 0): POV_CENTERED,
    }[(x, y)]


def _map_linux_axis_codes(axis_codes) -> tuple[dict[int, int], dict[int, int]]:
    """Map JS axis event numbers to shared X/Y/Z/R/U/V and hat axes."""
    try:
        codes = tuple(axis_codes)
    except TypeError as error:
        raise ValueError("Linux joystick axis map must be iterable") from error
    if any(type(code) is not int or not 0 <= code <= 255 for code in codes):
        raise ValueError("Linux joystick axis map is invalid")
    axis_numbers = {}
    hat_axes = {}
    for number, code in enumerate(codes):
        if code in _ABS_AXIS_TO_SLOT:
            axis_numbers.setdefault(number, _ABS_AXIS_TO_SLOT[code])
        elif code in (_ABS_HAT0X, _ABS_HAT0Y):
            hat_axes.setdefault(code, number)
    return axis_numbers, hat_axes


class _LinuxJoystickDevice:
    """Read one explicitly selected standard Linux joystick node without names."""

    def __init__(self, slot: int) -> None:
        if type(slot) is not int or not 0 <= slot < MAX_WINMM_SLOTS:
            raise ValueError("Linux joystick slot must be between 0 and 15")
        if sys.platform != "linux":
            raise OSError("Linux joystick input is unavailable on this platform")
        if not hasattr(os, "O_NOFOLLOW"):
            raise OSError("The platform cannot safely open a selected joystick node")
        import fcntl

        self._fcntl = fcntl
        self._fd = None
        self._buffer = bytearray()
        self._axes = [32767] * 6
        self._axis_available = [False] * 6
        self._buttons = 0
        self._observed_buttons = set()
        self._hat_x = 0
        self._hat_y = 0
        self._observed_hat = set()
        try:
            flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW
            fd = os.open(f"/dev/input/js{slot}", flags)
            if not stat.S_ISCHR(os.fstat(fd).st_mode):
                os.close(fd)
                raise OSError("Selected joystick node is not a character device")
            self._fd = fd
            self._axis_count = self._ioctl_count(_JSIOCGAXES)
            self._button_count = self._ioctl_count(_JSIOCGBUTTONS)
            if self._axis_count > _MAX_LINUX_AXES or self._button_count > _MAX_LINUX_BUTTONS:
                raise OSError("Selected joystick reports unsupported control counts")
            axis_map = bytearray(_MAX_LINUX_AXES)
            self._fcntl.ioctl(self._fd, _JSIOCGAXMAP, axis_map, True)
            self._axis_number_to_slot, self._hat_code_to_axis = _map_linux_axis_codes(
                axis_map[:self._axis_count],
            )
        except Exception:
            self.close()
            raise

    def _ioctl_count(self, request: int) -> int:
        result = bytearray(1)
        self._fcntl.ioctl(self._fd, request, result, True)
        return result[0]

    def poll(self) -> JoystickReading:
        if self._fd is None:
            raise OSError("Selected joystick is closed")
        event_size = struct.calcsize("@IhBB")
        for _index in range(_MAX_EVENTS_PER_POLL):
            ready, _writable, _exceptional = select.select([self._fd], [], [], 0)
            if not ready:
                break
            try:
                data = os.read(self._fd, event_size * _MAX_EVENTS_PER_POLL)
            except BlockingIOError:
                break
            if not data:
                raise OSError("Selected joystick disconnected")
            self._buffer.extend(data)
            if len(self._buffer) > event_size * (_MAX_EVENTS_PER_POLL + 1):
                raise OSError("Selected joystick event buffer exceeded its bound")
            while len(self._buffer) >= event_size:
                raw = bytes(self._buffer[:event_size])
                del self._buffer[:event_size]
                _timestamp, value, raw_type, number = struct.unpack("@IhBB", raw)
                self._apply_event(value, raw_type, number)
        return JoystickReading(
            tuple(self._axes), self._buttons,
            self._current_pov(),
            tuple(self._axis_available),
            frozenset(self._observed_buttons),
            self._pov_available(),
        )

    def _apply_event(self, value: int, raw_type: int, number: int) -> None:
        event_type = raw_type & ~_JS_EVENT_INIT
        if event_type == _JS_EVENT_AXIS:
            slot = self._axis_number_to_slot.get(number)
            if slot is not None:
                self._axes[slot] = _linux_axis_to_winmm(value)
                self._axis_available[slot] = True
            if number == self._hat_code_to_axis.get(_ABS_HAT0X):
                self._hat_x = -1 if value < 0 else 1 if value > 0 else 0
                self._observed_hat.add(_ABS_HAT0X)
            if number == self._hat_code_to_axis.get(_ABS_HAT0Y):
                self._hat_y = -1 if value < 0 else 1 if value > 0 else 0
                self._observed_hat.add(_ABS_HAT0Y)
        elif event_type == _JS_EVENT_BUTTON and number < 32:
            self._observed_buttons.add(number)
            if value:
                self._buttons |= 1 << number
            else:
                self._buttons &= ~(1 << number)

    def _pov_available(self) -> bool:
        return (
            _ABS_HAT0X in self._hat_code_to_axis
            and _ABS_HAT0Y in self._hat_code_to_axis
            and _ABS_HAT0X in self._observed_hat
            and _ABS_HAT0Y in self._observed_hat
        )

    def _current_pov(self) -> int:
        if not self._pov_available():
            return POV_CENTERED
        return _hat_to_pov(self._hat_x, self._hat_y)

    def close(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


class LinuxJoystickApi:
    """Open only selected `/dev/input/jsN` slots; never enumerate device nodes."""

    def open_slot(self, slot: int) -> _LinuxJoystickDevice:
        return _LinuxJoystickDevice(slot)


class LinuxJoystickBackend:
    """Poll only selected joystick slots while the owned canvas remains focused."""

    slot_label = "Linux joystick slot"

    def __init__(self, api=None) -> None:
        self._api = api
        self._devices = {}

    def _get_api(self):
        if self._api is None:
            if sys.platform != "linux":
                raise OSError("Linux joystick input is unavailable on this platform")
            self._api = LinuxJoystickApi()
        return self._api

    def poll(self, slots, *, enabled: bool, focused: bool):
        try:
            requested_slots = tuple(slots)
        except TypeError as error:
            raise ValueError("Linux joystick slots must be iterable") from error
        if any(type(slot) is not int or not 0 <= slot < MAX_WINMM_SLOTS
               for slot in requested_slots):
            raise ValueError("Invalid Linux joystick slot selection")
        selected_slots = tuple(sorted(set(requested_slots)))
        if type(enabled) is not bool or type(focused) is not bool:
            raise ValueError("Linux joystick permission state is invalid")
        if not enabled or not focused:
            self.close()
            return {}, {}
        for slot in tuple(self._devices):
            if slot not in selected_slots:
                self._close_slot(slot)
        if not selected_slots:
            return {}, {}
        readings = {}
        statuses = {}
        for slot in selected_slots:
            try:
                device = self._devices.get(slot)
                if device is None:
                    opener = getattr(self._get_api(), "open_slot", None)
                    if not callable(opener):
                        raise TypeError("Linux joystick API cannot open a selected slot")
                    device = opener(slot)
                    if not callable(getattr(device, "poll", None)) or not callable(
                            getattr(device, "close", None)):
                        raise TypeError("Linux joystick API returned an invalid slot")
                    self._devices[slot] = device
                reading = device.poll()
                if reading is not None and type(reading) is not JoystickReading:
                    raise TypeError("Linux joystick API returned an invalid reading")
                readings[slot] = reading
                statuses[slot] = "connected" if reading is not None else "disconnected"
            except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as error:
                self._close_slot(slot)
                readings[slot] = None
                statuses[slot] = f"unavailable ({type(error).__name__})"
        return readings, statuses

    def _close_slot(self, slot: int) -> None:
        device = self._devices.pop(slot, None)
        if device is not None:
            try:
                device.close()
            except (OSError, RuntimeError, AttributeError):
                pass

    def close(self) -> None:
        for slot in tuple(self._devices):
            self._close_slot(slot)


class LinuxCanvasPointerBridge:
    """Read typed XI2 events for one Tk canvas and dispatch them on the Tk thread."""

    def __init__(self, on_event, get_focus, get_enabled_sources, api=None) -> None:
        if not callable(on_event) or not callable(get_focus) or not callable(get_enabled_sources):
            raise TypeError("Canvas pointer callbacks must be callable")
        self.on_event = on_event
        self.get_focus = get_focus
        self.get_enabled_sources = get_enabled_sources
        self._api = api
        self._lock = Lock()
        self._thread = None
        self._stop_event = None
        self._events = []
        self._active = set()
        self._selected = frozenset()
        self._failed = False

    @property
    def attached(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    @property
    def unavailable_sources(self) -> frozenset[str]:
        with self._lock:
            if not self._failed:
                return frozenset()
            return frozenset(
                self._selected.intersection((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
            )

    def install(self, canvas_xid: int, enabled_sources=None) -> str:
        if type(canvas_xid) is not int or canvas_xid <= 0:
            raise ValueError("A valid owned canvas XID is required")
        if self.attached:
            if self.uninstall() is False:
                raise RuntimeError("Previous XI2 canvas stream has not stopped")
        selected = validate_sources(
            () if enabled_sources is None else enabled_sources,
        )
        # Shared mouse and touchpad motion already arrives through Tk Canvas bindings.
        pointer_sources = selected.intersection((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        if not pointer_sources:
            return "Shared mouse and touchpad input uses the focused Tk canvas."
        stop_event = Event()
        with self._lock:
            self._events.clear()
            self._active.clear()
            self._selected = frozenset(pointer_sources)
            self._failed = False
            self._stop_event = stop_event
        thread = Thread(
            target=self._read_canvas_stream,
            args=(canvas_xid, frozenset(pointer_sources), stop_event),
            name="shadowplayer-canvas-xi2-reader",
            daemon=True,
        )
        self._thread = thread
        try:
            thread.start()
        except Exception:
            with self._lock:
                self._failed = True
            self._thread = None
            raise
        return "Linux pointer events are limited to the selected canvas while Teach is focused."

    def _read_canvas_stream(self, canvas_xid, selected, stop_event) -> None:
        stream = None
        try:
            api = self._api
            if api is None:
                raise OSError("A registered Tk root is required for canvas-scoped XI2 input")
            opener = getattr(api, "open_canvas_pointer_stream", None)
            if not callable(opener):
                raise OSError("Canvas-scoped XI2 input is unavailable")
            # The adapter must create a separate Xlib connection owned by this reader thread.
            stream = opener(canvas_xid, selected)
            if (stream is None or not callable(getattr(stream, "read", None))
                    or not callable(getattr(stream, "close", None))):
                raise OSError("Canvas-scoped XI2 stream is invalid")
            while not stop_event.is_set():
                event = stream.read(0.05)
                if event is None:
                    stop_event.wait(0.005)
                    continue
                if type(event) is not PointerInput:
                    raise ValueError("Canvas-scoped XI2 event is invalid")
                if _POINTER_SOURCE_GROUP.get(event.source) not in selected:
                    continue
                with self._lock:
                    if len(self._events) >= _MAX_POINTER_EVENTS:
                        self._events.clear()
                        self._failed = True
                        break
                    self._events.append(event)
        except Exception:
            with self._lock:
                self._failed = True
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    with self._lock:
                        self._failed = True

    def drain(self) -> int:
        """Dispatch queued typed events on the caller thread after focus revalidation."""
        try:
            if self.get_focus() is not True:
                with self._lock:
                    self._events.clear()
                    active = tuple(self._active)
                    self._active.clear()
                for source, pointer_id in active:
                    try:
                        self.on_event(
                            PointerInput(source, pointer_id, 0.0, 0.0, False,
                                         phase="cancel"),
                        )
                    except Exception:
                        break
                return 0
            current_sources = validate_sources(self.get_enabled_sources())
        except Exception:
            with self._lock:
                self._events.clear()
                self._failed = True
            return 0
        with self._lock:
            events = tuple(self._events)
            self._events.clear()
            failed = self._failed
            active = tuple(self._active)
            if failed:
                self._active.clear()
        if failed:
            for source, pointer_id in active:
                try:
                    self.on_event(
                        PointerInput(source, pointer_id, 0.0, 0.0, False, phase="cancel")
                    )
                except Exception:
                    break
        dispatched = 0
        for event in events:
            try:
                if self.get_focus() is not True:
                    with self._lock:
                        self._events.clear()
                    break
                if _POINTER_SOURCE_GROUP.get(event.source) not in current_sources:
                    continue
                self.on_event(event)
                key = (event.source, event.pointer_id)
                with self._lock:
                    if event.phase in ("up", "leave", "cancel") or not event.contact:
                        self._active.discard(key)
                    else:
                        self._active.add(key)
                dispatched += 1
            except Exception:
                with self._lock:
                    self._failed = True
                    self._events.clear()
                break
        return dispatched

    def uninstall(self) -> bool:
        stop_event = self._stop_event
        if stop_event is not None:
            stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(0.25)
            if thread.is_alive():
                return False
        with self._lock:
            self._events.clear()
            self._active.clear()
            self._selected = frozenset()
            self._stop_event = None
        self._thread = None
        return True


# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
