"""Canvas-scoped input adapters for Signal Catch. OpenAI-Codex_beta_teach_inputs."""
# OpenAI-Codex_Source_Code_03
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_WinInputAQ

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from math import isfinite
import sys
import time


SOURCE_KEYBOARD = "Keyboard"
SOURCE_SHARED_POINTER = "Mouse / touchpad pointer"
SOURCE_TOUCHSCREEN = "Touchscreen"
SOURCE_STYLUS = "Stylus / pen"

# OpenAI-Codex_SourceCode04: these status keys are shared with the Teach renderer.
TOUCHSCREEN_RECONNECT_STATUS = "Touchscreen disconnected. Reconnect it, then start a new Teach round."
PEN_RECONNECT_STATUS = "Pen disconnected. Reconnect it, then start a new Teach round."

JOYSTICK_SOURCES = (
    "Game controller",
    "Steering wheel",
    "Accelerator pedal",
    "Brake pedal",
    "Clutch pedal",
    "Gear shifter",
    "Flight stick",
    "Throttle lever",
    "Rudder pedals",
    "Arcade stick",
)

SUPPORTED_SOURCES = (
    SOURCE_KEYBOARD,
    SOURCE_SHARED_POINTER,
    SOURCE_TOUCHSCREEN,
    SOURCE_STYLUS,
    *JOYSTICK_SOURCES,
)

JOYSTICK_AXES = ("X", "Y", "Z", "R", "U", "V")
MAX_WINMM_SLOTS = 16
POV_CENTERED = 0xFFFF
_WINMM_EXTRA_AXIS_FLAGS = (0x0001, 0x0002, 0x0004, 0x0008)  # JOYCAPS_HASZ/HASR/HASU/HASV
_WINMM_POV_FLAG = 0x0010  # JOYCAPS_HASPOV
_TEACH_POINTER_RELEASE_MAX_AGE = 0.1
_MAX_POINTER_CANCEL_BATCH = 512
_TYPED_POINTER_CANCEL_SOURCES = frozenset(("touch", "pen"))

WM_POINTERUPDATE = 0x0245
WM_POINTERDOWN = 0x0246
WM_POINTERUP = 0x0247
WM_POINTERLEAVE = 0x024A
WM_POINTERCAPTURECHANGED = 0x024C

WIN32_POINTER_TYPES = {2: "touch", 3: "pen", 4: "mouse", 5: "touchpad"}

_POINTER_SOURCE_NAMES = {
    "touch": SOURCE_TOUCHSCREEN,
    "pen": SOURCE_STYLUS,
    "touchpad": SOURCE_SHARED_POINTER,
    "mouse": SOURCE_SHARED_POINTER,
}


def _finite_number(value: object, label: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be numeric")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{label} is outside numeric range") from error
    if not isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def validate_sources(sources) -> frozenset[str]:
    """Return only explicitly selected supported sources."""
    try:
        selected = frozenset(sources)
    except TypeError as error:
        raise ValueError("Input sources must be iterable") from error
    if any(type(source) is not str or source not in SUPPORTED_SOURCES
           for source in selected):
        raise ValueError("Unsupported input source")
    return selected


def only_selected_joystick_sources_unavailable(enabled_sources, unavailable_sources) -> bool:
    """Report total loss only when every selected source is an unavailable joystick."""
    try:
        selected = frozenset(enabled_sources)
        unavailable = frozenset(unavailable_sources)
    except TypeError as error:
        raise ValueError("Input availability sources must be iterable") from error
    if (any(type(source) is not str or source not in SUPPORTED_SOURCES for source in selected)
            or any(type(source) is not str or source not in JOYSTICK_SOURCES
                   for source in unavailable)):
        raise ValueError("Input availability contains an unsupported source")
    joystick_sources = frozenset(JOYSTICK_SOURCES)
    selected_joysticks = selected.intersection(joystick_sources)
    return bool(selected_joysticks) and selected.issubset(joystick_sources) and selected_joysticks.issubset(unavailable)


def selected_sources_are_unavailable(enabled_sources, unavailable_sources) -> bool:
    """Report a failed Teach source only when every selected source is unavailable."""
    try:
        selected = validate_sources(enabled_sources)
        unavailable = frozenset(unavailable_sources)
    except TypeError as error:
        raise ValueError("Input availability sources must be iterable") from error
    if any(type(source) is not str or source not in SUPPORTED_SOURCES
           for source in unavailable):
        raise ValueError("Input availability contains an unsupported source")
    if not unavailable.issubset(selected):
        raise ValueError("Unavailable inputs must also be selected")
    return bool(selected) and selected.issubset(unavailable)


def combine_controls(values) -> float:
    """Combine concurrent sources; equal opposing inputs safely cancel."""
    checked = []
    for value in values:
        control = _finite_number(value, "Control value")
        if not -1 <= control <= 1:
            raise ValueError("Control value must be between -1 and 1")
        checked.append(control)
    if not checked:
        return 0.0
    positive = max((value for value in checked if value > 0), default=0.0)
    negative = max((-value for value in checked if value < 0), default=0.0)
    if positive == negative:
        return 0.0
    return positive if positive > negative else -negative


class TimedControlHistory:
    """Bounded control states for aligning sampled images to earlier input times."""

    CAPACITY = 4096

    def __init__(self):
        self._states = deque(maxlen=self.CAPACITY)

    def clear(self):
        self._states.clear()

    def record(self, timestamp: float, control: int | float, sources=(), *,
               active_sources=None, continuous_directions=0,
               continuous_present=False) -> bool:
        timestamp = _finite_number(timestamp, "Control timestamp")
        value = _finite_number(control, "Control value")
        if not -1 <= value <= 1:
            raise ValueError("Control value must be between -1 and 1")
        try:
            source_snapshot = frozenset(sources)
        except TypeError as error:
            raise ValueError("Control sources must be iterable") from error
        if (any(type(source) is not str for source in source_snapshot)
                or source_snapshot - set(SUPPORTED_SOURCES)):
            raise ValueError("Control sources must be selected input categories")
        if active_sources is None:
            active_snapshot = source_snapshot
        else:
            try:
                active_snapshot = frozenset(active_sources)
            except TypeError as error:
                raise ValueError("Active control sources must be iterable") from error
            if (any(type(source) is not str for source in active_snapshot)
                    or active_snapshot - set(SUPPORTED_SOURCES)
                    or active_snapshot - source_snapshot):
                raise ValueError("Active control sources must belong to the source snapshot")
        if (type(continuous_directions) is not int or not 0 <= continuous_directions <= 3
                or type(continuous_present) is not bool
                or continuous_directions and not continuous_present):
            raise ValueError("Continuous input evidence is invalid")
        if self._states:
            last_timestamp, last_control, last_sources, last_active, last_mask, last_present = self._states[-1]
            if timestamp < last_timestamp:
                raise ValueError("Control timestamps must be nondecreasing")
            if (value == last_control and source_snapshot == last_sources
                    and active_snapshot == last_active and continuous_directions == last_mask
                    and continuous_present == last_present):
                return False
        self._states.append((timestamp, value, source_snapshot, active_snapshot,
                             continuous_directions, continuous_present))
        return True

    def at(self, timestamp: float) -> float | None:
        timestamp = _finite_number(timestamp, "Observation timestamp")
        for state_timestamp, control, _sources, _active, _mask, _present in reversed(self._states):
            if state_timestamp <= timestamp:
                return control
        return None

    def at_with_sources(self, timestamp: float):
        """Return the control and de-identified source snapshot at one capture time."""
        timestamp = _finite_number(timestamp, "Observation timestamp")
        for state_timestamp, control, sources, _active, _mask, _present in reversed(self._states):
            if state_timestamp <= timestamp:
                return control, sources
        return None

    def at_snapshot(self, timestamp: float):
        """Return control, effective sources and non-neutral sources at capture time."""
        timestamp = _finite_number(timestamp, "Observation timestamp")
        for state_timestamp, control, sources, active_sources, _mask, _present in reversed(self._states):
            if state_timestamp <= timestamp:
                return control, sources, active_sources
        return None

    def active_sources_between(self, start: float, end: float):
        """Return non-neutral sources observed from start through end, inclusive."""
        start = _finite_number(start, "Control interval start")
        end = _finite_number(end, "Control interval end")
        if end < start:
            raise ValueError("Control interval end must not precede its start")
        active = set()
        prior = frozenset()
        for timestamp, _control, _sources, active_sources, _mask, _present in self._states:
            if timestamp <= start:
                prior = active_sources
            elif timestamp <= end:
                active.update(active_sources)
            else:
                break
        active.update(prior)
        return frozenset(active)

    def teach_evidence_between(self, start, end):
        """Return interval directions, end presence, start directions and overlap."""
        end = _finite_number(end, "Control interval end")
        if start is not None:
            start = _finite_number(start, "Control interval start")
            if end < start:
                raise ValueError("Control interval end must not precede its start")
        directions = 0
        present = False
        found_end = False
        start_directions = 0
        overlap = False
        for timestamp, _control, _sources, _active, mask, has_control in reversed(self._states):
            if timestamp > end:
                continue
            if not found_end:
                present = has_control
                found_end = True
            directions |= mask
            overlap = overlap or mask == 3
            if start is not None and timestamp <= start:
                start_directions = mask
                break
        return directions, present, start_directions, overlap

    @property
    def count(self):
        return len(self._states)


@dataclass(frozen=True)
class AxisCalibration:
    minimum: int = 0
    center: int = 32767
    maximum: int = 65535
    deadzone: float = 0.08
    inverted: bool = False
    unipolar: bool = False
    zero_at_max: bool = False

    def __post_init__(self):
        if any(type(value) is not int for value in
               (self.minimum, self.center, self.maximum)):
            raise ValueError("Axis calibration values must be integers")
        if not 0 <= self.minimum < self.maximum <= 65535:
            raise ValueError("Axis calibration requires min < max")
        if self.unipolar:
            if not self.minimum <= self.center <= self.maximum:
                raise ValueError("Unipolar zero position must stay within min/max")
        elif not self.minimum < self.center < self.maximum:
            raise ValueError("Bipolar axis calibration requires min < center < max")
        deadzone = _finite_number(self.deadzone, "Dead zone")
        if not 0 <= deadzone < 1:
            raise ValueError("Dead zone must be in [0, 1)")
        if type(self.inverted) is not bool:
            raise ValueError("Axis inversion must be boolean")
        if type(self.unipolar) is not bool or type(self.zero_at_max) is not bool:
            raise ValueError("Axis polarity settings must be boolean")
        if self.zero_at_max and not self.unipolar:
            raise ValueError("Zero-at-maximum applies only to unipolar axes")

    def apply(self, raw_value: int) -> float:
        if type(raw_value) is not int or not 0 <= raw_value <= 65535:
            raise ValueError("WinMM axis value must be an unsigned 16-bit integer")
        if self.unipolar:
            if self.zero_at_max:
                value = (self.maximum - raw_value) / (self.maximum - self.minimum)
            else:
                value = (raw_value - self.minimum) / (self.maximum - self.minimum)
        else:
            if raw_value < self.center:
                value = (raw_value - self.center) / (self.center - self.minimum)
            else:
                value = (raw_value - self.center) / (self.maximum - self.center)
        value = max(-1.0, min(1.0, value))
        magnitude = abs(value)
        if magnitude <= self.deadzone:
            value = 0.0
        else:
            magnitude = (magnitude - self.deadzone) / (1 - self.deadzone)
            value = (1 if value > 0 else -1) * magnitude
        return -value if self.inverted else value


@dataclass(frozen=True)
class JoystickBinding:
    source: str
    slot: int = 0
    axis: str | None = "X"
    calibration: AxisCalibration | None = None
    left_button: int | None = 0
    right_button: int | None = 1
    use_pov: bool = True

    def __post_init__(self):
        if self.source not in JOYSTICK_SOURCES:
            raise ValueError("Binding must use a supported WinMM input source")
        if self.calibration is None:
            pedals = {"Accelerator pedal", "Brake pedal", "Clutch pedal",
                      "Throttle lever"}
            object.__setattr__(
                self, "calibration", AxisCalibration(unipolar=self.source in pedals),
            )
        elif not isinstance(self.calibration, AxisCalibration):
            raise ValueError("Axis calibration is invalid")
        if type(self.slot) is not int or not 0 <= self.slot < MAX_WINMM_SLOTS:
            raise ValueError("WinMM slot must be between 0 and 15")
        if self.axis is not None and self.axis not in JOYSTICK_AXES:
            raise ValueError("Unknown WinMM axis")
        for button in (self.left_button, self.right_button):
            if button is not None and (type(button) is not int or not 0 <= button < 32):
                raise ValueError("Button mapping must be between 0 and 31 or disabled")
        if type(self.use_pov) is not bool:
            raise ValueError("POV mapping must be boolean")


@dataclass(frozen=True)
class JoystickReading:
    axes: tuple[int, int, int, int, int, int]
    buttons: int
    pov: int = POV_CENTERED
    axis_available: tuple[bool, bool, bool, bool, bool, bool] | None = None
    observed_buttons: frozenset[int] | None = None
    pov_available: bool = True

    def __post_init__(self):
        if (not isinstance(self.axes, tuple) or len(self.axes) != 6
                or any(type(value) is not int or not 0 <= value <= 65535
                       for value in self.axes)):
            raise ValueError("WinMM reading must contain six unsigned 16-bit axes")
        if type(self.buttons) is not int or not 0 <= self.buttons <= 0xFFFFFFFF:
            raise ValueError("WinMM button mask is invalid")
        if type(self.pov) is not int or not (0 <= self.pov < 36000 or self.pov == POV_CENTERED):
            raise ValueError("WinMM POV value is invalid")
        if self.axis_available is not None and (
                type(self.axis_available) is not tuple or len(self.axis_available) != 6
                or any(type(value) is not bool for value in self.axis_available)):
            raise ValueError("Joystick axis availability is invalid")
        if self.observed_buttons is not None:
            try:
                observed = frozenset(self.observed_buttons)
            except TypeError as error:
                raise ValueError("Joystick button observations are invalid") from error
            if any(type(button) is not int or not 0 <= button < 32 for button in observed):
                raise ValueError("Joystick button observations are invalid")
            object.__setattr__(self, "observed_buttons", observed)
        if type(self.pov_available) is not bool:
            raise ValueError("Joystick POV availability must be boolean")


def _pov_control(pov: int) -> float:
    if pov == POV_CENTERED:
        return 0.0
    angle = pov % 36000
    if 22500 <= angle < 31500:
        return -1.0
    if 4500 <= angle < 13500:
        return 1.0
    return 0.0


def _joystick_reading_components(binding: JoystickBinding,
                                 reading: JoystickReading) -> tuple[float, ...]:
    """Return the calibrated axis, button and POV components from one reading."""
    values = []
    if binding.axis is not None:
        axis_index = JOYSTICK_AXES.index(binding.axis)
        if reading.axis_available is None or reading.axis_available[axis_index]:
            values.append(binding.calibration.apply(reading.axes[axis_index]))
    if (binding.left_button is not None
            and (reading.observed_buttons is None
                 or binding.left_button in reading.observed_buttons)
            and reading.buttons & (1 << binding.left_button)):
        values.append(-1.0)
    if (binding.right_button is not None
            and (reading.observed_buttons is None
                 or binding.right_button in reading.observed_buttons)
            and reading.buttons & (1 << binding.right_button)):
        values.append(1.0)
    if binding.use_pov and reading.pov_available:
        values.append(_pov_control(reading.pov))
    return tuple(values)


def _joystick_mapping_available(binding: JoystickBinding,
                                reading: JoystickReading) -> bool:
    """Return whether at least one configured control was actually observed."""
    if binding.axis is not None:
        axis_index = JOYSTICK_AXES.index(binding.axis)
        if reading.axis_available is None or reading.axis_available[axis_index]:
            return True
    if reading.observed_buttons is None:
        if binding.left_button is not None or binding.right_button is not None:
            return True
    elif any(button in reading.observed_buttons for button in
             (binding.left_button, binding.right_button) if button is not None):
        return True
    return binding.use_pov and reading.pov_available


def _has_opposing_components(values) -> bool:
    """Report whether one polling snapshot contains both control directions."""
    has_positive = any(value > 0 for value in values)
    has_negative = any(value < 0 for value in values)
    return has_positive and has_negative


def map_joystick_reading(binding: JoystickBinding, reading: JoystickReading) -> float:
    """Map calibrated continuous axes, discrete buttons and an optional hat."""
    return combine_controls(_joystick_reading_components(binding, reading))


def valid_winmm_identity(value):
    """Validate the private, non-serial product and capability tuple."""
    if type(value) is not list or len(value) != 16 or any(type(v) is not int for v in value):
        return False
    if not (1 <= value[0] <= 65535 and 1 <= value[1] <= 65535
            and 0 <= value[2] <= 32 and value[3] in (0, 1)):
        return False
    return all((lo == hi == -1) or (0 <= lo < hi <= 65535)
               for lo, hi in zip(value[4::2], value[5::2], strict=True))


class WinMMJoystickApi:
    """Lazy WinMM access retaining only control capabilities for selected slots."""

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("WinMM joystick input is available only on Windows")
        import ctypes

        class JoyInfoEx(ctypes.Structure):
            _fields_ = [
                ("dwSize", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32),
                ("dwXpos", ctypes.c_uint32), ("dwYpos", ctypes.c_uint32),
                ("dwZpos", ctypes.c_uint32), ("dwRpos", ctypes.c_uint32),
                ("dwUpos", ctypes.c_uint32), ("dwVpos", ctypes.c_uint32),
                ("dwButtons", ctypes.c_uint32), ("dwButtonNumber", ctypes.c_uint32),
                ("dwPOV", ctypes.c_uint32), ("dwReserved1", ctypes.c_uint32),
                ("dwReserved2", ctypes.c_uint32),
            ]

        class JoyCapsW(ctypes.Structure):
            _fields_ = [
                ("wMid", ctypes.c_uint16), ("wPid", ctypes.c_uint16),
                # OpenAI-Codex_WinInputAQ: never inspect the product name.
                ("_unused_name", ctypes.c_uint16 * 32),
                ("wXmin", ctypes.c_uint), ("wXmax", ctypes.c_uint),
                ("wYmin", ctypes.c_uint), ("wYmax", ctypes.c_uint),
                ("wZmin", ctypes.c_uint), ("wZmax", ctypes.c_uint),
                ("wNumButtons", ctypes.c_uint),
                ("_unused_period_min", ctypes.c_uint), ("_unused_period_max", ctypes.c_uint),
                ("wRmin", ctypes.c_uint), ("wRmax", ctypes.c_uint),
                ("wUmin", ctypes.c_uint), ("wUmax", ctypes.c_uint),
                ("wVmin", ctypes.c_uint), ("wVmax", ctypes.c_uint),
                ("wCaps", ctypes.c_uint), ("wMaxAxes", ctypes.c_uint),
                ("wNumAxes", ctypes.c_uint), ("wMaxButtons", ctypes.c_uint),
                ("_unused_names", ctypes.c_uint16 * (32 + 260)),
            ]

        self._ctypes = ctypes
        self._info_type = JoyInfoEx
        self._caps_type = JoyCapsW
        self._library = ctypes.WinDLL("winmm", use_last_error=True)
        self._library.joyGetNumDevs.restype = ctypes.c_uint
        self._library.joyGetNumDevs.argtypes = []
        self._library.joyGetPosEx.restype = ctypes.c_uint
        self._library.joyGetPosEx.argtypes = [ctypes.c_uint, ctypes.POINTER(JoyInfoEx)]
        self._library.joyGetDevCapsW.restype = ctypes.c_uint
        self._library.joyGetDevCapsW.argtypes = [
            ctypes.c_size_t, ctypes.POINTER(JoyCapsW), ctypes.c_uint,
        ]

    def joy_get_num_devs(self) -> int:
        return int(self._library.joyGetNumDevs())

    def _read_capabilities(self, slot):
        caps = self._caps_type()
        if self._library.joyGetDevCapsW(
            slot, self._ctypes.byref(caps), self._ctypes.sizeof(caps),
        ) != 0:
            return None
        if not (0 <= caps.wNumAxes <= caps.wMaxAxes <= len(JOYSTICK_AXES)
                and 0 <= caps.wNumButtons <= caps.wMaxButtons <= 32):
            return None

        ranges = (
            (caps.wXmin, caps.wXmax), (caps.wYmin, caps.wYmax), (caps.wZmin, caps.wZmax),
            (caps.wRmin, caps.wRmax), (caps.wUmin, caps.wUmax), (caps.wVmin, caps.wVmax),
        )
        valid_ranges = tuple(0 <= minimum < maximum <= 65535 for minimum, maximum in ranges)
        extra = tuple(bool(caps.wCaps & flag) for flag in _WINMM_EXTRA_AXIS_FLAGS)
        standard_axes = caps.wNumAxes - sum(extra)
        standard_ranges = valid_ranges[:2]
        if (not 0 <= standard_axes <= sum(standard_ranges)
                or any(present and not valid for present, valid in zip(extra, valid_ranges[2:], strict=True))):
            return None

        # X and Y have no dedicated flags. A single standard axis with two
        # plausible ranges cannot prove which of those controls is available.
        standard = standard_ranges if standard_axes == sum(standard_ranges) else (False, False)
        axis_ranges = tuple(
            limits if present else None
            for limits, present in zip(ranges, (*standard, *extra), strict=True)
        )
        return (caps.wMid, caps.wPid), (axis_ranges, caps.wNumButtons, bool(caps.wCaps & _WINMM_POV_FLAG))

    def joy_get_pos_ex(self, slot: int) -> JoystickReading | None:
        sample = self._sample(slot)
        return sample[0] if sample is not None else None

    def _sample(self, slot, *, identified=False, expected=None):
        if type(slot) is not int or not 0 <= slot < MAX_WINMM_SLOTS:
            return None
        capabilities = self._read_capabilities(slot)
        if capabilities is None:
            return None
        product, controls = capabilities
        # OpenAI-Codex_WinInputAQ: compare only non-serial product and control capabilities.
        identity = None
        if identified:
            (ranges, buttons, pov) = controls
            identity = [*product, buttons, int(pov),
                        *(value for limits in ranges for value in (limits or (-1, -1)))]
            if not valid_winmm_identity(identity) or expected is not None and identity != expected:
                return None

        info = self._info_type()
        info.dwSize = self._ctypes.sizeof(info)
        info.dwFlags = 0x000000FF  # JOY_RETURNALL
        result = self._library.joyGetPosEx(slot, self._ctypes.byref(info))
        # Poll both sides of the reading so a hot-plug change cannot grant old controls.
        if result != 0 or self._read_capabilities(slot) != capabilities:
            return None

        axis_ranges, button_count, pov_available = controls
        raw_axes = (info.dwXpos, info.dwYpos, info.dwZpos, info.dwRpos, info.dwUpos, info.dwVpos)
        if any(limits is not None and not limits[0] <= value <= limits[1]
               for value, limits in zip(raw_axes, axis_ranges, strict=True)):
            return None
        pov = info.dwPOV if pov_available else POV_CENTERED
        if pov == 0xFFFFFFFF:  # A sign-extended centered value from a legacy driver.
            pov = POV_CENTERED
        if not (0 <= pov < 36000 or pov == POV_CENTERED):
            return None
        reading = JoystickReading(
            tuple(value if limits is not None else 0 for value, limits in zip(raw_axes, axis_ranges, strict=True)),
            info.dwButtons & ((1 << button_count) - 1), pov,
            axis_available=tuple(limits is not None for limits in axis_ranges),
            observed_buttons=frozenset(range(button_count)),
            pov_available=pov_available,
        )
        return reading, identity


class WinMMJoystickBackend:
    """Poll only selected slots after explicit enablement and canvas focus."""

    slot_label = "WinMM slot"

    def __init__(self, api=None):
        self._api = api

    def _get_api(self):
        if self._api is None:
            self._api = WinMMJoystickApi()
        return self._api

    def poll_identified(self, expected, *, enabled, focused):
        """Read only selected slots, checking the product before and after each sample."""
        if type(enabled) is not bool or type(focused) is not bool:
            raise ValueError("Invalid WinMM permission")
        if not enabled or not focused:
            return {}, {}, {}
        if type(expected) is not dict or any(
            type(slot) is not int or not 0 <= slot < MAX_WINMM_SLOTS
            or (identity is not None and not valid_winmm_identity(identity))
            for slot, identity in expected.items()
        ):
            raise ValueError("Invalid WinMM binding")
        if not expected:
            return {}, {}, {}
        api = self._get_api()
        count = api.joy_get_num_devs()
        if type(count) is not int or not 0 <= count <= 0xFFFFFFFF:
            raise ValueError("Invalid WinMM device count")
        readings, statuses, identities = {}, {}, {}
        for slot, identity in sorted(expected.items()):
            sample = api._sample(slot, identified=True, expected=identity) if slot < count else None
            readings[slot] = sample[0] if sample else None
            statuses[slot] = "connected" if sample else "disconnected"
            if sample:
                identities[slot] = sample[1]
        return readings, statuses, identities

    def poll(self, slots, *, enabled: bool, focused: bool):
        if not enabled or not focused:
            return {}, {}
        selected_slots = tuple(sorted(set(slots)))
        if any(type(slot) is not int or not 0 <= slot < MAX_WINMM_SLOTS
               for slot in selected_slots):
            raise ValueError("Invalid WinMM slot selection")
        if not selected_slots:
            return {}, {}
        try:
            api = self._get_api()
            count = api.joy_get_num_devs()
            if type(count) is not int or not 0 <= count <= 0xFFFFFFFF:
                raise ValueError("Invalid WinMM device count")
            readings = {}
            statuses = {}
            for slot in selected_slots:
                reading = api.joy_get_pos_ex(slot) if slot < count else None
                if reading is not None and not isinstance(reading, JoystickReading):
                    raise ValueError("Invalid WinMM joystick response")
                readings[slot] = reading
                statuses[slot] = "connected" if reading is not None else "disconnected"
            return readings, statuses
        except (OSError, RuntimeError) as error:
            return ({slot: None for slot in selected_slots},
                    {slot: f"unavailable ({type(error).__name__})" for slot in selected_slots})


@dataclass(frozen=True)
class PointerInput:
    source: str
    pointer_id: int
    x: float
    y: float
    contact: bool
    pressure: float | None = None
    phase: str = "update"

    def __post_init__(self):
        if self.source not in _POINTER_SOURCE_NAMES:
            raise ValueError("Unsupported pointer source")
        if type(self.pointer_id) is not int or self.pointer_id < 0:
            raise ValueError("Pointer ID is invalid")
        for label, value in (("Pointer x", self.x), ("Pointer y", self.y)):
            _finite_number(value, label)
        if type(self.contact) is not bool:
            raise ValueError("Pointer contact state must be boolean")
        if self.pressure is not None:
            pressure = _finite_number(self.pressure, "Pen pressure")
            if not 0 <= pressure <= 1:
                raise ValueError("Pen pressure must be between 0 and 1")
        if self.phase not in ("down", "update", "up", "leave", "cancel"):
            raise ValueError("Unknown pointer phase")


class PointerAccumulator:
    """Keep only active, canvas-local pointer positions in short-term memory."""

    def __init__(self):
        self._pointers: dict[tuple[str, int], PointerInput] = {}

    @property
    def active_count(self):
        return len(self._pointers)

    def update(self, event: PointerInput):
        key = (event.source, event.pointer_id)
        if event.phase in ("up", "leave", "cancel") or not event.contact:
            self._pointers.pop(key, None)
        else:
            self._pointers[key] = event

    def clear(self):
        self._pointers.clear()

    def clear_source(self, source: str):
        for key in tuple(self._pointers):
            if key[0] == source:
                self._pointers.pop(key, None)

    def control(self, paddle_x: float, canvas_width: float) -> float:
        paddle_x = _finite_number(paddle_x, "Paddle position")
        canvas_width = _finite_number(canvas_width, "Canvas width")
        if canvas_width <= 0:
            raise ValueError("Canvas width must be positive")
        values = []
        for pointer in self._pointers.values():
            pressure = pointer.pressure if pointer.pressure is not None else 1.0
            target_delta = (float(pointer.x) - paddle_x) / max(1.0, canvas_width / 2)
            values.append(max(-1.0, min(1.0, target_delta)) * pressure)
        return combine_controls(values)

    def has_opposing_controls(self, paddle_x: float, canvas_width: float) -> bool:
        """Check effective contact directions before their values are combined."""
        paddle_x = _finite_number(paddle_x, "Paddle position")
        canvas_width = _finite_number(canvas_width, "Canvas width")
        if canvas_width <= 0:
            raise ValueError("Canvas width must be positive")
        directions = 0
        for pointer in self._pointers.values():
            pressure = pointer.pressure if pointer.pressure is not None else 1.0
            delta = (float(pointer.x) - paddle_x) / max(1.0, canvas_width / 2)
            value = max(-1.0, min(1.0, delta)) * pressure
            directions |= 1 if value < 0 else 2 if value > 0 else 0
        return directions == 3

    def controls_by_source(self, paddle_x: float, canvas_width: float) -> dict[str, float]:
        """Return active pointer controls by native pointer type, without identities."""
        paddle_x = _finite_number(paddle_x, "Paddle position")
        canvas_width = _finite_number(canvas_width, "Canvas width")
        if canvas_width <= 0:
            raise ValueError("Canvas width must be positive")
        values: dict[str, list[float]] = {}
        for pointer in self._pointers.values():
            pressure = pointer.pressure if pointer.pressure is not None else 1.0
            target_delta = (float(pointer.x) - paddle_x) / max(1.0, canvas_width / 2)
            values.setdefault(pointer.source, []).append(
                max(-1.0, min(1.0, target_delta)) * pressure
            )
        return {
            source: combine_controls(controls)
            for source, controls in values.items()
        }


@dataclass(frozen=True)
class NativePointerEvent:
    source: str
    pointer_id: int
    x: float
    y: float
    contact: bool
    pressure: float | None = None


@dataclass(frozen=True)
class _Win32PointerCancellation:
    """One all-contact withdrawal assembled from the Win32 router's active IDs."""

    contacts: tuple[tuple[str, int], ...]


class PointerMessageRouter:
    """Translate injected WM_POINTER messages without requiring a real window."""

    def __init__(self, api, on_event, *, _batch_cancellations=False):
        self.api = api
        self.on_event = on_event
        self._batch_cancellations = _batch_cancellations
        self._active: dict[int, str] = {}

    def clear(self):
        contacts = tuple((source, pointer_id) for pointer_id, source in self._active.items())
        self._active.clear()
        if self._batch_cancellations and len(contacts) > 1:
            self.on_event(_Win32PointerCancellation(contacts))
            return
        for source, pointer_id in contacts:
            self.on_event(PointerInput(source, pointer_id, 0.0, 0.0, False, phase="cancel"))

    def _cancel_pointer(self, pointer_id):
        source = self._active.pop(pointer_id, None)
        if source is not None:
            self.on_event(PointerInput(source, pointer_id, 0.0, 0.0, False, phase="cancel"))

    def process(self, message, wparam, *, focused: bool, enabled_sources):
        selected = validate_sources(enabled_sources)
        pointer_sources = selected.intersection(
            (SOURCE_SHARED_POINTER, SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        if not focused or not pointer_sources:
            self.clear()
            return False
        if message == WM_POINTERCAPTURECHANGED:
            self.clear()
            return True
        if message not in (WM_POINTERDOWN, WM_POINTERUPDATE, WM_POINTERUP, WM_POINTERLEAVE):
            return False
        pointer_id = int(wparam) & 0xFFFF
        if pointer_id == 0:  # The application reserves zero for legacy mouse motion.
            return False
        prior_source = self._active.get(pointer_id)
        if message in (WM_POINTERUP, WM_POINTERLEAVE):
            if prior_source is None:
                return False
            self._active.pop(pointer_id, None)
            self.on_event(PointerInput(prior_source, pointer_id, 0.0, 0.0,
                                       False, phase="up" if message == WM_POINTERUP else "leave"))
            return True
        event = self.api.read_pointer(pointer_id)
        if (not isinstance(event, NativePointerEvent)
                or type(event.pointer_id) is not int or event.pointer_id != pointer_id
                or type(event.source) is not str
                or _POINTER_SOURCE_NAMES.get(event.source) not in pointer_sources
                or (prior_source is not None and event.source != prior_source)
                or event.contact is not True):
            # A missing, replaced or non-contact read cannot establish a normal release.
            self._cancel_pointer(pointer_id)
            return False
        try:
            sample = PointerInput(event.source, pointer_id, event.x, event.y,
                                  event.contact, event.pressure,
                                  phase="down" if message == WM_POINTERDOWN else "update")
        except ValueError:
            self._cancel_pointer(pointer_id)
            return False
        self._active[pointer_id] = event.source
        self.on_event(sample)
        return True


def _win32_pointer_structures(ctypes):
    """Build Win32 ABI structures without loading any native library."""
    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]

    class Rect(ctypes.Structure):
        _fields_ = [("left", ctypes.c_int32), ("top", ctypes.c_int32),
                    ("right", ctypes.c_int32), ("bottom", ctypes.c_int32)]

    class PointerInfo(ctypes.Structure):
        _fields_ = [
            ("pointerType", ctypes.c_uint32), ("pointerId", ctypes.c_uint32),
            ("frameId", ctypes.c_uint32), ("pointerFlags", ctypes.c_uint32),
            ("sourceDevice", ctypes.c_void_p), ("hwndTarget", ctypes.c_void_p),
            ("ptPixelLocation", Point), ("ptHimetricLocation", Point),
            ("ptPixelLocationRaw", Point), ("ptHimetricLocationRaw", Point),
            ("dwTime", ctypes.c_uint32), ("historyCount", ctypes.c_uint32),
            ("InputData", ctypes.c_int32), ("dwKeyStates", ctypes.c_uint32),
            ("PerformanceCount", ctypes.c_uint64), ("ButtonChangeType", ctypes.c_int32),
        ]

    class PointerPenInfo(ctypes.Structure):
        _fields_ = [("pointerInfo", PointerInfo), ("penFlags", ctypes.c_uint32),
                    ("penMask", ctypes.c_uint32), ("pressure", ctypes.c_uint32),
                    ("rotation", ctypes.c_uint32), ("tiltX", ctypes.c_int32),
                    ("tiltY", ctypes.c_int32)]

    class PointerTouchInfo(ctypes.Structure):
        _fields_ = [("pointerInfo", PointerInfo), ("touchFlags", ctypes.c_uint32),
                    ("touchMask", ctypes.c_uint32), ("rcContact", Rect),
                    ("rcContactRaw", Rect), ("orientation", ctypes.c_uint32),
                    ("pressure", ctypes.c_uint32)]

    return Point, Rect, PointerInfo, PointerPenInfo, PointerTouchInfo


class _NativeWin32PointerApiBase:
    """Minimal Win32 pointer access. Construct only after explicit Teach opt-in."""

    def __init__(self, *, user32=None, ctypes_module=None):
        if user32 is None and sys.platform != "win32":
            raise RuntimeError("WM_POINTER input is available only on Windows")
        if ctypes_module is None:
            import ctypes as ctypes_module
        ctypes = ctypes_module
        Point, Rect, PointerInfo, PointerPenInfo, PointerTouchInfo = _win32_pointer_structures(ctypes)
        self._ctypes = ctypes
        self._point_type = Point
        self._pointer_info_type = PointerInfo
        self._pen_info_type = PointerPenInfo
        self._touch_info_type = PointerTouchInfo
        self._user32 = user32 if user32 is not None else ctypes.WinDLL("user32", use_last_error=True)
        self._user32.GetPointerType.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        self._user32.GetPointerType.restype = ctypes.c_int
        self._user32.GetPointerInfo.argtypes = [ctypes.c_uint32, ctypes.POINTER(PointerInfo)]
        self._user32.GetPointerInfo.restype = ctypes.c_int
        self._user32.GetPointerPenInfo.argtypes = [ctypes.c_uint32, ctypes.POINTER(PointerPenInfo)]
        self._user32.GetPointerPenInfo.restype = ctypes.c_int
        self._user32.GetPointerTouchInfo.argtypes = [ctypes.c_uint32, ctypes.POINTER(PointerTouchInfo)]
        self._user32.GetPointerTouchInfo.restype = ctypes.c_int
        self._user32.ScreenToClient.argtypes = [ctypes.c_void_p, ctypes.POINTER(Point)]
        self._user32.ScreenToClient.restype = ctypes.c_int

    def read_pointer(self, pointer_id: int, hwnd=None) -> NativePointerEvent | None:
        ctypes = self._ctypes
        pointer_type = ctypes.c_uint32()
        info = self._pointer_info_type()
        if (not self._user32.GetPointerType(pointer_id, ctypes.byref(pointer_type))
                or not self._user32.GetPointerInfo(pointer_id, ctypes.byref(info))):
            return None
        kind = WIN32_POINTER_TYPES.get(pointer_type.value)
        if (kind is None or info.pointerId != pointer_id or info.pointerType != pointer_type.value
                or info.pointerFlags & 0x00008000):  # POINTER_FLAG_CANCELED
            return None
        point = self._point_type(info.ptPixelLocation.x, info.ptPixelLocation.y)
        target = hwnd if hwnd is not None else info.hwndTarget
        if not target or not self._user32.ScreenToClient(target, ctypes.byref(point)):
            return None
        contact = bool(info.pointerFlags & 0x00000004)  # POINTER_FLAG_INCONTACT
        pressure = None
        if kind == "pen":
            pen = self._pen_info_type()
            if self._user32.GetPointerPenInfo(pointer_id, ctypes.byref(pen)) and pen.penMask & 0x00000001:
                if 0 <= pen.pressure <= 1024:
                    pressure = pen.pressure / 1024.0
        elif kind == "touch":
            touch = self._touch_info_type()
            if self._user32.GetPointerTouchInfo(pointer_id, ctypes.byref(touch)) and touch.touchMask & 0x00000004:
                if 0 <= touch.pressure <= 1024:
                    pressure = touch.pressure / 1024.0
        return NativePointerEvent(kind, int(pointer_id), float(point.x), float(point.y), contact, pressure)

    def register_touchpad_window(self, hwnd, enabled: bool) -> bool:
        register = getattr(self._user32, "RegisterTouchpadCapableWindow", None)
        if register is None:
            return False
        register.argtypes = [self._ctypes.c_void_p, self._ctypes.c_int]
        register.restype = self._ctypes.c_int
        return bool(register(hwnd, int(bool(enabled))))


class Win32CanvasPointerBridge:
    """Subclass exactly the selected Tk canvas while a focused Teach round runs."""

    def __init__(self, on_event, get_focus, get_enabled_sources, api=None):
        self.on_event = on_event
        self.get_focus = get_focus
        self.get_enabled_sources = get_enabled_sources
        self._api = api
        self._router = None
        self._hwnd = None
        self._old_proc = None
        self._callback = None
        self.touchpad_registered = False
        self._subclass_installed = False
        self._enabled = False

    @property
    def attached(self):
        return self._subclass_installed or self.touchpad_registered

    def install(self, hwnd: int, enabled_sources=None):
        if self.attached:
            self.uninstall()
            if self.attached:
                raise RuntimeError("Previous canvas pointer handler is still attached")
        selected = validate_sources(enabled_sources or ())
        api = self._api if self._api is not None else NativeWin32PointerApi()
        self._api = api
        self._router = PointerMessageRouter(
            type("CanvasPointerReader", (), {
                "read_pointer": lambda _self, pointer_id: api.read_pointer(pointer_id, hwnd),
            })(), self.on_event, _batch_cancellations=True,
        )
        if not hasattr(api, "install_canvas_subclass"):
            raise RuntimeError("Win32 pointer subclass API is unavailable")
        try:
            if SOURCE_SHARED_POINTER in selected:
                self.touchpad_registered = bool(api.register_touchpad_window(hwnd, True))
                if self.touchpad_registered:
                    self._hwnd = hwnd
            self._old_proc, self._callback = api.install_canvas_subclass(hwnd, self._wndproc)
            self._subclass_installed = True
            self._hwnd = hwnd
            self._enabled = True
        except Exception:
            self._enabled = False
            if SOURCE_SHARED_POINTER in selected:
                try:
                    if api.register_touchpad_window(hwnd, False):
                        self.touchpad_registered = False
                except Exception:
                    pass
            if self.touchpad_registered or self._subclass_installed:
                self._hwnd = hwnd
            if not self.attached:
                self._hwnd = None
                self._router = None
                self._old_proc = None
                self._callback = None
            raise
        return ("Canvas pointer input enabled; PT_TOUCHPAD gesture registration available."
                if self.touchpad_registered else
                "Canvas touch/pen enabled; touchpad uses the shared Windows pointer path.")

    def _wndproc(self, hwnd, message, wparam, lparam):
        if not self._enabled or int(message) not in (
                WM_POINTERDOWN, WM_POINTERUPDATE, WM_POINTERUP,
                WM_POINTERLEAVE, WM_POINTERCAPTURECHANGED):
            return self._api.call_previous(self._old_proc, hwnd, message, wparam, lparam)
        router = self._router
        if router is not None:
            try:
                handled = router.process(
                    int(message), int(wparam), focused=bool(self.get_focus()),
                    enabled_sources=self.get_enabled_sources(),
                )
                if handled:
                    return 0
            except Exception:
                router.clear()
        return self._api.call_previous(self._old_proc, hwnd, message, wparam, lparam)

    def uninstall(self):
        self._enabled = False
        if self._router is not None:
            self._router.clear()
        if self._hwnd is None:
            return True
        if self._subclass_installed:
            try:
                restored = self._api.restore_canvas_subclass(
                    self._hwnd, self._old_proc, self._callback,
                )
            except Exception:
                restored = False
            if restored:
                self._subclass_installed = False
                self._old_proc = None
                self._callback = None
                self._router = None
        touchpad_disabled = True
        if self.touchpad_registered:
            try:
                touchpad_disabled = bool(self._api.register_touchpad_window(self._hwnd, False))
            except Exception:
                touchpad_disabled = False
            if touchpad_disabled:
                self.touchpad_registered = False
        if not self.attached:
            self._hwnd = None
            self._old_proc = None
            self._callback = None
            self._router = None
        return not self.attached and touchpad_disabled


class NativeWin32PointerApi(_NativeWin32PointerApiBase):
    """Win32 window procedures are installed only for the focused Teach canvas."""

    def install_canvas_subclass(self, hwnd: int, callback):
        ctypes = self._ctypes
        winfunctype = getattr(ctypes, "WINFUNCTYPE", None)
        if winfunctype is None:
            raise RuntimeError("Win32 window procedures are unavailable")
        wndproc_type = winfunctype(
            ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t,
        )
        callback_ref = wndproc_type(callback)
        user32 = self._user32
        set_window_long = getattr(user32, "SetWindowLongPtrW", None)
        if set_window_long is None:
            set_window_long = user32.SetWindowLongW
        set_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        set_window_long.restype = ctypes.c_void_p
        get_window_long = getattr(user32, "GetWindowLongPtrW", None)
        if get_window_long is None:
            get_window_long = user32.GetWindowLongW
        get_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_window_long.restype = ctypes.c_void_p
        set_last_error = getattr(ctypes, "set_last_error", None)
        if set_last_error is not None:
            set_last_error(0)
        expected_previous = get_window_long(hwnd, -4)
        callback_address = ctypes.cast(callback_ref, ctypes.c_void_p).value
        try:
            result = set_window_long(hwnd, -4, ctypes.cast(callback_ref, ctypes.c_void_p))
        except Exception:
            # If the OS call failed after changing the procedure, preserve a safe
            # forwarding callback and its best available predecessor for cleanup.
            self._wndproc_type = wndproc_type
            self._callback_ref = callback_ref
            self._subclass_previous = expected_previous
            try:
                current = get_window_long(hwnd, -4)
            except Exception:
                current = callback_address
            if current == callback_address:
                return expected_previous, callback_ref
            self._callback_ref = None
            self._subclass_previous = None
            raise
        get_last_error = getattr(ctypes, "get_last_error", None)
        error = get_last_error() if get_last_error is not None else 0
        if not result:
            current = get_window_long(hwnd, -4)
            if current == callback_address:
                # A zero previous procedure cannot be chained. Restore the observed one
                # only while our callback is still at the top of the window chain.
                restored = set_window_long(hwnd, -4, expected_previous)
                after = get_window_long(hwnd, -4)
                expected_address = (expected_previous.value
                                    if isinstance(expected_previous, ctypes.c_void_p)
                                    else expected_previous)
                if after != expected_address:
                    self._wndproc_type = wndproc_type
                    self._callback_ref = callback_ref
                    self._subclass_previous = expected_previous
                    return expected_previous, callback_ref
            if error:
                raise OSError(error, "Could not attach the Teach canvas pointer handler")
            raise OSError("SetWindowLongPtrW returned no previous procedure")
        self._wndproc_type = wndproc_type
        self._callback_ref = callback_ref
        self._subclass_previous = result
        # SetWindowLongPtrW's return is the procedure actually replaced. Use it
        # as the chain target even if another subclass changed between query and set.
        return result, callback_ref

    def restore_canvas_subclass(self, hwnd: int, previous, callback_ref):
        ctypes = self._ctypes
        set_window_long = getattr(self._user32, "SetWindowLongPtrW", None)
        if set_window_long is None:
            set_window_long = self._user32.SetWindowLongW
        get_window_long = getattr(self._user32, "GetWindowLongPtrW", None)
        if get_window_long is None:
            get_window_long = self._user32.GetWindowLongW
        callback_address = ctypes.cast(callback_ref, ctypes.c_void_p).value
        current = get_window_long(hwnd, -4)
        if current != callback_address:
            return False
        set_last_error = getattr(ctypes, "set_last_error", None)
        if set_last_error is not None:
            set_last_error(0)
        result = set_window_long(hwnd, -4, previous)
        get_last_error = getattr(ctypes, "get_last_error", None)
        error = get_last_error() if get_last_error is not None else 0
        if not result and error:
            return False
        restored = get_window_long(hwnd, -4)
        previous_address = previous.value if isinstance(previous, ctypes.c_void_p) else previous
        if restored != previous_address:
            return False
        self._callback_ref = None
        self._subclass_previous = None
        return True

    def call_previous(self, previous, hwnd, message, wparam, lparam):
        ctypes = self._ctypes
        call = self._user32.CallWindowProcW
        call.restype = ctypes.c_ssize_t
        call.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
                         ctypes.c_size_t, ctypes.c_ssize_t]
        return call(previous, hwnd, message, wparam, lparam)


class InputDeviceSession:
    """Ephemeral selected inputs; no device identities or preferences are persisted."""

    def __init__(self, *, joystick_backend=None, pointer_bridge=None):
        self.enabled_sources = frozenset((SOURCE_KEYBOARD,))
        self.bindings = {source: JoystickBinding(source) for source in JOYSTICK_SOURCES}
        if joystick_backend is None:
            if sys.platform.startswith("linux"):
                from shadowplayer_worker.devices.linux_inputs import LinuxJoystickBackend

                joystick_backend = LinuxJoystickBackend()
            else:
                joystick_backend = WinMMJoystickBackend()
        self.joystick_backend = joystick_backend
        self.pointer_bridge = pointer_bridge
        self.pointers = PointerAccumulator()
        self._teach_pointer_release: tuple[str, float] | None = None
        self.active = False
        self.status: dict[str, str] = {}
        self.unavailable_sources: frozenset[str] = frozenset()
        self._pointer_unavailable_sources: frozenset[str] = frozenset()
        self._last_native_pointer_at = 0.0
        self.last_control_sources: frozenset[str] = frozenset()
        self.last_control_values: tuple[tuple[str, float], ...] = ()
        self.last_pointer_conflict = False
        self.last_control_value: float | None = None
        self.last_control_at = 0.0
        self.last_joystick_conflict = False
        self.pointer_revision = 0
        self._last_controller_values: tuple[tuple[str, float], ...] = ()
        self._last_paddle_x = 0.0
        self._last_canvas_width = 1.0

    @property
    def keyboard_enabled(self):
        return SOURCE_KEYBOARD in self.enabled_sources

    def configure(self, enabled_sources, bindings=None):
        self.stop()
        self.enabled_sources = validate_sources(enabled_sources)
        if bindings is not None:
            if not isinstance(bindings, dict):
                raise ValueError("Joystick bindings must be a mapping")
            updated = dict(self.bindings)
            for source, binding in bindings.items():
                if source not in JOYSTICK_SOURCES or not isinstance(binding, JoystickBinding):
                    raise ValueError("Invalid joystick binding")
                if binding.source != source:
                    raise ValueError("Binding source does not match its selection")
                updated[source] = binding
            self.bindings = updated
        self.status = {}
        self.unavailable_sources = frozenset()
        self._pointer_unavailable_sources = frozenset()

    @property
    def only_selected_joystick_sources_unavailable(self):
        return only_selected_joystick_sources_unavailable(
            self.enabled_sources, self.unavailable_sources,
        )

    @property
    def selected_sources_are_unavailable(self):
        return selected_sources_are_unavailable(
            self.enabled_sources, self.unavailable_sources,
        )

    def _cancel_pointer_contacts(self, contacts: tuple[tuple[str, int], ...]):
        removed = False
        for source, pointer_id in contacts:
            source_name = _POINTER_SOURCE_NAMES[source]
            if source_name not in self.enabled_sources:
                continue
            # Cancellation invalidates pending evidence for this source only.
            release = self._teach_pointer_release
            if release is not None and release[0] == source_name:
                self._teach_pointer_release = None
            if self.pointers._pointers.pop((source, pointer_id), None) is not None:
                removed = True
        if removed:
            self._refresh_pointer_snapshot(time.monotonic())

    def receive_pointer(self, event: PointerInput | tuple[PointerInput, ...] | _Win32PointerCancellation):
        """Apply one pointer event or a withdrawal of multiple contacts in one snapshot."""
        if not self.active:
            return
        if type(event) is _Win32PointerCancellation:
            self._cancel_pointer_contacts(event.contacts)
            return
        if type(event) is tuple:
            if not 2 <= len(event) <= _MAX_POINTER_CANCEL_BATCH:
                return
            keys = set()
            for cancellation in event:
                if (type(cancellation) is not PointerInput
                        or type(cancellation.phase) is not str or cancellation.phase != "cancel"
                        or cancellation.contact is not False
                        or type(cancellation.source) is not str
                        or cancellation.source not in _TYPED_POINTER_CANCEL_SOURCES
                        or type(cancellation.pointer_id) is not int or cancellation.pointer_id < 0):
                    return
                key = (cancellation.source, cancellation.pointer_id)
                if key in keys:
                    return
                keys.add(key)
            self._cancel_pointer_contacts(tuple(keys))
            return

        if not isinstance(event, PointerInput):
            return
        source_name = _POINTER_SOURCE_NAMES[event.source]
        if source_name not in self.enabled_sources:
            return
        if event.phase == "cancel":
            self._cancel_pointer_contacts(((event.source, event.pointer_id),))
            return
        if source_name in self._pointer_unavailable_sources:
            return

        previous_pointer = self.pointers._pointers.get((event.source, event.pointer_id))
        had_matching_contact = bool(previous_pointer is not None and previous_pointer.contact)
        self._teach_pointer_release = None
        if event.source != "mouse":
            # Do not count a legacy mouse event promoted from the same native pointer twice.
            self.pointers.clear_source("mouse")
        self.pointers.update(event)
        still_active = any(
            _POINTER_SOURCE_NAMES[pointer.source] == source_name
            for pointer in self.pointers._pointers.values()
        )
        event_at = time.monotonic()
        if (event.phase == "up" and not event.contact and had_matching_contact
                and not still_active):
            self._teach_pointer_release = (source_name, event_at)
        self._last_native_pointer_at = event_at
        self._refresh_pointer_snapshot(self._last_native_pointer_at)

    def record_shared_pointer(self, x: float, y: float):
        if not self.active or SOURCE_SHARED_POINTER not in self.enabled_sources:
            return
        # WM_POINTER may be promoted to legacy mouse motion; prefer its typed event.
        if time.monotonic() - self._last_native_pointer_at < 0.35:
            return
        self._teach_pointer_release = None
        self.pointers.update(PointerInput("mouse", 0, float(x), float(y), True))
        self._refresh_pointer_snapshot(time.monotonic())

    def cancel_shared_pointer(self):
        """End canvas-local mouse and touchpad input without recording a release."""
        if not self.active or SOURCE_SHARED_POINTER not in self.enabled_sources:
            return
        self.pointers.clear_source("mouse")
        self.pointers.clear_source("touchpad")
        release = self._teach_pointer_release
        if release is not None and release[0] == SOURCE_SHARED_POINTER:
            self._teach_pointer_release = None
        # Refresh even after the last contact ended so a prior release snapshot expires.
        self._refresh_pointer_snapshot(time.monotonic())

    def clear_pointer(self):
        self.pointers.clear()
        self._teach_pointer_release = None
        self.last_pointer_conflict = False

    def consume_teach_pointer_release_values(self, at=None):
        """Consume one fresh normal pointer release for Teach evidence only."""
        release = self._teach_pointer_release
        self._teach_pointer_release = None
        if release is None or not self.active:
            return ()
        source, released_at = release
        now = time.monotonic()
        evidence_at = now if at is None else _finite_number(at, "Teach pointer release time")
        if (now < released_at or evidence_at < released_at or evidence_at > now
                or now - released_at > _TEACH_POINTER_RELEASE_MAX_AGE
                or evidence_at - released_at > _TEACH_POINTER_RELEASE_MAX_AGE
                or source not in self.enabled_sources
                or source in self._pointer_unavailable_sources):
            return ()
        return ((source, 0.0),)

    def poll(self, *, focused: bool, canvas_handle: int | None = None,
             paddle_x: float = 0.0, canvas_width: float = 1.0):
        if not focused:
            self.stop()
            return None
        contributors = []
        controller_values = []
        previous_controller_values = self._last_controller_values
        joystick_components = []
        self.last_control_sources = frozenset()
        self.last_control_values = ()
        self.last_pointer_conflict = False
        self.last_joystick_conflict = False
        self.last_control_value = None
        self._last_paddle_x = paddle_x
        self._last_canvas_width = canvas_width
        self.unavailable_sources = self._pointer_unavailable_sources
        typed_pointer_sources = self.enabled_sources.intersection((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        if not self.active:
            self.active = True
            self.status = {}
            selected_pointer = self.enabled_sources.intersection(
                (SOURCE_SHARED_POINTER, SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
            if selected_pointer and self.pointer_bridge is not None and canvas_handle is not None:
                try:
                    self.status["pointer"] = self.pointer_bridge.install(
                        canvas_handle, self.enabled_sources,
                    )
                except (OSError, RuntimeError, AttributeError) as error:
                    self.status["pointer"] = (
                        f"unavailable ({type(error).__name__}). The native pointer bridge is inactive."
                    )
                    self._pointer_unavailable_sources = typed_pointer_sources
        waiting_pointer_sources = frozenset()
        if self.pointer_bridge is not None:
            drain = getattr(self.pointer_bridge, "drain", None)
            if callable(drain):
                try:
                    drain()
                except (OSError, RuntimeError, AttributeError, TypeError, ValueError) as error:
                    self._pointer_unavailable_sources = typed_pointer_sources
                    self.status["pointer"] = (
                        f"unavailable ({type(error).__name__}); no typed pointer input is active"
                    )
                else:
                    try:
                        reported_waiting = getattr(self.pointer_bridge, "waiting_pointer_sources", None)
                    except Exception:
                        reported_waiting = None  # Optional presentation data cannot change the input result.
                    if type(reported_waiting) is frozenset:
                        waiting_pointer_sources = frozenset(
                            source for source in reported_waiting
                            if type(source) is str and source in (SOURCE_TOUCHSCREEN, SOURCE_STYLUS)
                        )
            bridge_unavailable = getattr(self.pointer_bridge, "unavailable_sources", None)
            if bridge_unavailable is not None:
                try:
                    pointer_sources = validate_sources(bridge_unavailable) & typed_pointer_sources
                except (TypeError, ValueError):
                    pointer_sources = typed_pointer_sources
                self._pointer_unavailable_sources |= pointer_sources
        self.unavailable_sources = self._pointer_unavailable_sources
        if self._pointer_unavailable_sources:
            if SOURCE_TOUCHSCREEN in self._pointer_unavailable_sources:
                self.pointers.clear_source("touch")
            if SOURCE_STYLUS in self._pointer_unavailable_sources:
                self.pointers.clear_source("pen")
            release = self._teach_pointer_release
            if (self._pointer_unavailable_sources == typed_pointer_sources
                    or (release is not None and release[0] in self._pointer_unavailable_sources)):
                self._teach_pointer_release = None
        joystick_sources = self.enabled_sources.intersection(JOYSTICK_SOURCES)
        controls = []
        if joystick_sources:
            selected = {source: self.bindings[source] for source in joystick_sources}
            readings, slot_status = self.joystick_backend.poll(
                (binding.slot for binding in selected.values()), enabled=True, focused=True,
            )
            slot_label = getattr(self.joystick_backend, "slot_label", "selected slot")
            unavailable_sources = set()
            for source, binding in selected.items():
                slot_state = slot_status.get(binding.slot, "disconnected")
                reading = readings.get(binding.slot)
                mapped = reading is not None and _joystick_mapping_available(binding, reading)
                if mapped:
                    components = _joystick_reading_components(binding, reading)
                    joystick_components.extend(components)
                    value = combine_controls(components)
                    controls.append(value)
                    contributors.append((source, value))
                    controller_values.append((source, value))
                else:
                    unavailable_sources.add(source)
                connection, _, suffix = slot_state.partition(" (")
                if reading is not None and connection == "connected":
                    detail = suffix.removesuffix(")")
                    if not mapped:
                        reason = f"no controls mapped; {detail}" if detail else "no controls mapped"
                        slot_state = f"unavailable ({reason})"
                    elif (binding.axis is not None and reading.axis_available is not None
                          and not reading.axis_available[JOYSTICK_AXES.index(binding.axis)]):
                        reason = "selected axis unavailable"
                        if detail:
                            reason += f"; {detail}"
                        slot_state = f"connected ({reason})"
                self.status[source] = f"{slot_state} · {slot_label} {binding.slot}"
            self.unavailable_sources = self.unavailable_sources.union(unavailable_sources)
        self.last_joystick_conflict = _has_opposing_components(joystick_components)
        if SOURCE_SHARED_POINTER in self.enabled_sources:
            self.status.setdefault("pointer", "Mouse and touchpad share one pointer path on the focused canvas.")
        waiting_pointer_sources -= self._pointer_unavailable_sources
        # A partial XI2 subscription needs the same per-source new-round notice.
        if self._pointer_unavailable_sources != typed_pointer_sources:
            waiting_pointer_sources |= self._pointer_unavailable_sources
        if SOURCE_TOUCHSCREEN in self.enabled_sources:
            self.status["touchscreen"] = (
                TOUCHSCREEN_RECONNECT_STATUS if SOURCE_TOUCHSCREEN in waiting_pointer_sources
                else "Touchscreen input is limited to the focused canvas."
            )
        if SOURCE_STYLUS in self.enabled_sources:
            self.status["stylus"] = (
                PEN_RECONNECT_STATUS if SOURCE_STYLUS in waiting_pointer_sources
                else "Stylus input is limited to the focused canvas."
            )
        pointer_controls = self.pointers.controls_by_source(paddle_x, canvas_width)
        self.last_pointer_conflict = self.pointers.has_opposing_controls(paddle_x, canvas_width)
        if pointer_controls:
            controls.append(self.pointers.control(paddle_x, canvas_width))
            contributors.extend(
                (_POINTER_SOURCE_NAMES[source], value)
                for source, value in pointer_controls.items()
            )
        self.last_control_values = tuple(contributors)
        self.last_control_sources = frozenset(source for source, _value in contributors)
        current_controller_values = tuple(controller_values)
        if current_controller_values != previous_controller_values:
            self._teach_pointer_release = None
        self._last_controller_values = current_controller_values
        if not joystick_sources and not self.enabled_sources.intersection(
                (SOURCE_SHARED_POINTER, SOURCE_TOUCHSCREEN, SOURCE_STYLUS)):
            self.last_control_at = time.monotonic()
            return None
        self.last_control_value = combine_controls(controls)
        self.last_control_at = time.monotonic()
        return self.last_control_value

    def _refresh_pointer_snapshot(self, timestamp):
        if not self.active:
            return
        self.pointer_revision += 1
        self.last_pointer_conflict = self.pointers.has_opposing_controls(
            self._last_paddle_x, self._last_canvas_width,
        )
        pointer_controls = self.pointers.controls_by_source(
            self._last_paddle_x, self._last_canvas_width,
        )
        pointer_values = tuple(
            (_POINTER_SOURCE_NAMES[source], value)
            for source, value in pointer_controls.items()
        )
        self.last_control_values = (
            self._last_controller_values + pointer_values
        )
        self.last_control_sources = frozenset(
            source for source, _value in self.last_control_values
        )
        controls = [value for _source, value in self._last_controller_values]
        if self.pointers.active_count:
            controls.append(self.pointers.control(
                self._last_paddle_x, self._last_canvas_width,
            ))
        if (self.enabled_sources.intersection(JOYSTICK_SOURCES)
                or self.enabled_sources.intersection(
                    (SOURCE_SHARED_POINTER, SOURCE_TOUCHSCREEN, SOURCE_STYLUS))):
            self.last_control_value = combine_controls(controls)
        else:
            self.last_control_value = None
        self.last_control_at = timestamp

    def stop(self):
        cleanup_pending = False
        bridge_attached = bool(getattr(self.pointer_bridge, "attached", False))
        if self.pointer_bridge is not None and (self.active or bridge_attached):
            try:
                cleanup_pending = self.pointer_bridge.uninstall() is False
            except (OSError, RuntimeError, AttributeError):
                cleanup_pending = True
        close_backend = getattr(self.joystick_backend, "close", None)
        if callable(close_backend):
            try:
                close_backend()
            except (OSError, RuntimeError, AttributeError):
                cleanup_pending = True
        self.pointers.clear()
        self._teach_pointer_release = None
        self.active = False
        self.last_control_sources = frozenset()
        self.last_control_values = ()
        self.last_pointer_conflict = False
        self.last_control_value = None
        self.last_joystick_conflict = False
        self._last_controller_values = ()
        self.unavailable_sources = frozenset()
        self._pointer_unavailable_sources = frozenset()
        self._last_native_pointer_at = 0.0
        for source in JOYSTICK_SOURCES:
            if source in self.enabled_sources:
                self.status[source] = "stopped"
        for key in ("pointer", "touchscreen", "stylus"):
            if key in self.status:
                self.status[key] = "stopped"
        if cleanup_pending:
            self.status["pointer"] = "Input cleanup is pending; input is disabled."


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_Observed41
# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SourceCode04
