"""Consent-scoped local controller sampling for the native desktop.

OpenAI-Codex_Inputs
OpenAI-Codex_ControlMap
OpenAI-Codex_CalibRuntime
OpenAI-Codex_SourceCode02
OpenAI-Codex_DeviceOverlapV
OpenAI-Codex_SharedButtonW
OpenAI-Codex_WinInputAQ
OpenAI-Codex_HostIdentityBA
"""

from __future__ import annotations

import sys

from shadowplayer_worker.devices.input_devices import (
    JOYSTICK_AXES,
    JOYSTICK_SOURCES,
    SUPPORTED_SOURCES,
    AxisCalibration,
    JoystickBinding,
    JoystickReading,
    combine_controls,
    _has_opposing_components,
    _joystick_reading_components,
    valid_winmm_identity,
)


# OpenAI-Codex_HostIdentityBA: Select the platform validator without importing Linux on Windows.
def _identity_validator():
    if sys.platform == "win32":
        return valid_winmm_identity
    if sys.platform.startswith("linux"):
        from shadowplayer_worker.devices.linux_inputs import valid_linux_identity
        return valid_linux_identity
    raise ValueError("invalid_device_request")

def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid_device_request")
    return value


def _keys(params, *names):
    if type(params) is not dict or set(params) != set(names):
        raise ValueError("invalid_device_request")


# OpenAI-Codex_CalibRuntime: share the same strict axis contract for test and poll.
def _axis_calibration(values):
    if type(values) is not list or len(values) != 7:
        raise ValueError("invalid_device_request")
    minimum, center, maximum = (_integer(value, 0, 65535) for value in values[:3])
    deadzone = _integer(values[3], 0, 99)
    unipolar, inverted, zero_at_max = (_integer(value, 0, 1) for value in values[4:])
    if not minimum < center < maximum or zero_at_max and not unipolar:
        raise ValueError("invalid_device_request")
    return AxisCalibration(minimum=minimum, center=center, maximum=maximum,
                           deadzone=deadzone / 100, unipolar=bool(unipolar),
                           inverted=bool(inverted), zero_at_max=bool(zero_at_max))


# OpenAI-Codex_ControlMap: accept one explicit control per selected source.
def _binding(index, slot, control, *buttons, calibration=None):
    index = _integer(index, 4, len(SUPPORTED_SOURCES) - 1)
    slot = _integer(slot, 0, 15)
    axis = left = right = None
    use_pov = False
    if calibration is not None and (type(control) is not int or buttons):
        raise ValueError("invalid_device_request")
    if type(control) is int and not buttons:
        axis = JOYSTICK_AXES[_integer(control, 0, len(JOYSTICK_AXES) - 1)]
    elif control == "pov" and not buttons:
        use_pov = True
    elif control == "buttons" and len(buttons) == 2:
        left, right = (_integer(button, 0, 31) for button in buttons)
        if left == right:
            raise ValueError("invalid_device_request")
    else:
        raise ValueError("invalid_device_request")
    return index, JoystickBinding(
        JOYSTICK_SOURCES[index - 4], slot, axis, calibration=calibration,
        left_button=left, right_button=right, use_pov=use_pov,
    )


def _control_keys(binding):
    # Each button is a physical control, even when it belongs to a different pair.
    if binding.axis is not None:
        return frozenset(((binding.slot, "axis", binding.axis),))
    if binding.use_pov:
        return frozenset(((binding.slot, "pov"),))
    return frozenset((binding.slot, "button", button)
                     for button in (binding.left_button, binding.right_button))


class NativeDevices:
    """Own only explicitly selected slots. No backend is opened during construction."""

    def __init__(self, *, backend=None):
        self._backend = backend
        self._polling = False

    def _get_backend(self):
        if self._backend is None:
            if sys.platform == "win32":
                from shadowplayer_worker.devices.input_devices import WinMMJoystickBackend
                self._backend = WinMMJoystickBackend()
            elif sys.platform.startswith("linux"):
                from shadowplayer_worker.devices.linux_inputs import LinuxJoystickBackend
                self._backend = LinuxJoystickBackend()
            else:
                raise ValueError("device_backend_unavailable")
        return self._backend

    def close(self):
        backend, self._backend = self._backend, None
        self._polling = False
        if backend is not None:
            close = getattr(backend, "close", None)
            if callable(close):
                close()

    def _read(self, bindings, identities=None):
        valid_identity = _identity_validator() if identities is not None else None
        backend = self._get_backend()
        observed = {}
        if identities is None:
            readings, statuses = backend.poll(
                tuple(binding.slot for _, binding in bindings), enabled=True, focused=True,
            )
        else:
            # OpenAI-Codex_HostIdentityBA: merge expectations before reading a shared slot.
            slots = {}
            for index, binding in bindings:
                expected = identities[index]
                previous = slots.get(binding.slot)
                if previous is not None and expected is not None and previous != expected:
                    raise ValueError("invalid_device_request")
                slots[binding.slot] = previous if expected is None else expected
            readings, statuses, observed = backend.poll_identified(slots, enabled=True, focused=True)
            if any(type(mapping) is not dict or any(
                    type(slot) is not int or slot not in slots for slot in mapping)
                    for mapping in (readings, statuses, observed)):
                raise ValueError("invalid_device_request")
            # Do not accept a connected reading without a valid, matching observation.
            observed = {slot: identity for slot, identity in observed.items()
                        if valid_identity(identity) and
                        (slots[slot] is None or slots[slot] == identity)}
        states = []
        values = []
        for index, binding in bindings:
            reading = readings.get(binding.slot)
            status = statuses.get(binding.slot)
            if (identities is not None and binding.slot not in observed
                    or not isinstance(reading, JoystickReading) or type(status) is not str or not (
                        status == "connected" or
                        (status == "connected (six-axis limit; extra axes unavailable)" if identities is not None
                         else status.startswith("connected ("))
                    )):
                states.append([index, "unavailable"])
                continue
            if binding.axis is not None:
                axis = JOYSTICK_AXES.index(binding.axis)
                unavailable = reading.axis_available is not None and not reading.axis_available[axis]
                reason = "axis_unavailable"
            elif binding.use_pov:
                unavailable = not reading.pov_available
                reason = "pov_unavailable"
            else:
                # Both buttons must have been observed before a released value is neutral.
                unavailable = (reading.observed_buttons is None
                               or binding.left_button not in reading.observed_buttons
                               or binding.right_button not in reading.observed_buttons)
                reason = "buttons_unavailable"
            if unavailable:
                states.append([index, reason])
            else:
                values.append((index, _joystick_reading_components(binding, reading)))
                states.append([index, "connected"])
        value = None
        if len(values) == len(bindings) and values:
            # Check raw components before either a button pair or separate slots are combined.
            components = tuple(part for _, parts in values for part in parts)
            if _has_opposing_components(components):
                involved = {index for index, parts in values if any(parts)}
                states = [[index, "direction_conflict" if index in involved else state]
                          for index, state in states]
                self.close()
            else:
                value = combine_controls(combine_controls(parts) for _, parts in values)
        result = {"value": value, "states": states}
        if identities is not None:
            complete = all(binding.slot in observed for _, binding in bindings)
            result["identities"] = ([[index, observed[binding.slot]] for index, binding in bindings]
                                    if complete else [])
            if not complete:
                self.close()
        return result
    def _poll(self, params):
        identified = type(params) is dict and "identities" in params
        _keys(params, "selected", "bindings", "focused", *(("identities",) if identified else ()))
        selected = _integer(params["selected"], 0, (1 << len(SUPPORTED_SOURCES)) - 1)
        if type(params["focused"]) is not bool or type(params["bindings"]) is not list:
            raise ValueError("invalid_device_request")
        if len(params["bindings"]) > len(JOYSTICK_SOURCES):
            raise ValueError("invalid_device_request")
        bindings = []
        seen = set()
        controls = set()
        for entry in params["bindings"]:
            if type(entry) is not list or len(entry) not in (3, 5, 10):
                raise ValueError("invalid_device_request")
            if len(entry) == 10:
                index, binding = _binding(*entry[:3], calibration=_axis_calibration(entry[3:]))
            else:
                index, binding = _binding(*entry)
            keys = _control_keys(binding)
            if index in seen or not selected & (1 << index) or not controls.isdisjoint(keys):
                raise ValueError("invalid_device_request")
            seen.add(index)
            controls.update(keys)
            bindings.append((index, binding))
        identities = None
        if identified:
            entries = params["identities"]
            if type(entries) is not list or len(entries) != len(bindings):
                raise ValueError("invalid_device_request")
            identities = {}
            for entry in entries:
                if type(entry) is not list or len(entry) != 2:
                    raise ValueError("invalid_device_request")
                index = _integer(entry[0], 4, len(SUPPORTED_SOURCES) - 1)
                if index not in seen or index in identities or (entry[1] is not None and not _identity_validator()(entry[1])):
                    raise ValueError("invalid_device_request")
                identities[index] = entry[1]
            if list(identities) != sorted(seen):
                raise ValueError("invalid_device_request")
        expected = {i for i in range(4, len(SUPPORTED_SOURCES)) if selected & (1 << i)}
        if not params["focused"] or not expected:
            self.close()
            result = {"value": None, "states": []}
        elif seen != expected:
            self.close()
            result = {"value": None, "states": [[i, "unbound"] for i in sorted(expected - seen)]}
        else:
            self._polling = True
            return self._read(sorted(bindings, key=lambda item: item[0]), identities)
        if identified:
            result["identities"] = []
        return result

    def _test(self, params):
        if type(params) is not dict:
            raise ValueError("invalid_device_request")
        identified = "identities" in params
        identities = None
        if identified:
            entries = params["identities"]
            if type(entries) is not list or len(entries) != 1 or type(entries[0]) is not list or len(entries[0]) != 2:
                raise ValueError("invalid_device_request")
            index, expected = entries[0]
            if type(index) is not int or index != params.get("index"):
                raise ValueError("invalid_device_request")
            if expected is not None and not _identity_validator()(expected):
                raise ValueError("invalid_device_request")
            identities = {index: expected}
            params = {key: value for key, value in params.items() if key != "identities"}
        calibration = None
        if "axis" in params:
            if "calibration" in params:
                _keys(params, "index", "slot", "axis", "focused", "calibration")
                calibration = _axis_calibration(params["calibration"])
            else:
                _keys(params, "index", "slot", "axis", "focused")
            control = (_integer(params["axis"], 0, len(JOYSTICK_AXES) - 1),)
        elif "pov" in params:
            _keys(params, "index", "slot", "pov", "focused")
            if params["pov"] is not True:
                raise ValueError("invalid_device_request")
            control = ("pov",)
        else:
            _keys(params, "index", "slot", "buttons", "focused")
            buttons = params["buttons"]
            if type(buttons) is not list or len(buttons) != 2:
                raise ValueError("invalid_device_request")
            control = ("buttons", *buttons)
        if type(params["focused"]) is not bool or not params["focused"] or self._polling:
            raise ValueError("invalid_device_request")
        binding = _binding(params["index"], params["slot"], *control, calibration=calibration)
        try:
            return self._read([binding], identities)
        finally:
            self.close()

    def handle(self, op: str, params: dict) -> dict:
        """Read only selected controls during Teach or one explicitly requested test."""
        try:
            if op == "devices_poll":
                return self._poll(params)
            if op == "devices_test":
                return self._test(params)
            raise ValueError("invalid_device_request")
        except (ValueError, TypeError, AttributeError, OSError, RuntimeError):
            self.close()
            raise ValueError("invalid_device_request") from None
