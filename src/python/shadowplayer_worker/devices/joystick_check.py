"""Bounded, read-only sampling of one Teach joystick mapping."""

from dataclasses import dataclass
from threading import Condition, Lock, Thread
from time import monotonic

from .input_devices import (
    JOYSTICK_AXES, POV_CENTERED, JoystickBinding, JoystickReading,
    _has_opposing_components, _pov_control,
)


POLL_MS = 100
CHECK_SECONDS = 15.0
_CHECK_SLOT = Lock()


@dataclass(frozen=True, slots=True)
class JoystickCheckReading:
    slot: int
    axis: str | None
    axis_state: str
    raw: int | None
    calibrated: float | None
    left: tuple[int | None, str]
    right: tuple[int | None, str]
    pov_state: str
    pov: int | None
    conflict: bool


def describe_reading(binding: JoystickBinding, reading: JoystickReading) -> JoystickCheckReading:
    """Report confirmed capabilities separately from unknown values and neutral input."""
    raw = calibrated = None
    axis_state = "unassigned"
    if binding.axis is not None:
        index = JOYSTICK_AXES.index(binding.axis)
        axis_state = "unknown" if reading.axis_available is None else "unobserved"
        if reading.axis_available is not None and reading.axis_available[index]:
            axis_state = "measured"
            raw = reading.axes[index]
            calibrated = binding.calibration.apply(raw)

    def button(number):
        if number is None:
            return number, "unassigned"
        if reading.observed_buttons is None:
            return number, "unknown"
        if number not in reading.observed_buttons:
            return number, "unobserved"
        return number, "pressed" if reading.buttons & (1 << number) else "released"

    left, right = button(binding.left_button), button(binding.right_button)
    pov_state, pov = "unassigned", None
    if binding.use_pov:
        if not reading.pov_available:
            pov_state = "unobserved"
        elif reading.pov == POV_CENTERED:
            pov_state = "neutral"
        else:
            pov_state, pov = "measured", reading.pov

    components = []
    if calibrated is not None:
        components.append(calibrated)
    if left[1] == "pressed":
        components.append(-1.0)
    if right[1] == "pressed":
        components.append(1.0)
    if pov is not None:
        components.append(_pov_control(pov))
    return JoystickCheckReading(
        binding.slot, binding.axis, axis_state, raw, calibrated, left, right,
        pov_state, pov, _has_opposing_components(components),
    )


class JoystickCheck:
    """Run one explicit session with at most one pending read and one result.

    The UI issues each read separately. Cancellation clears the result immediately.
    The worker keeps ownership of the backend until any in-flight native call returns.
    """

    def __init__(self, binding, backend_factory, *, clock=monotonic):
        if type(binding) is not JoystickBinding or not callable(backend_factory):
            raise ValueError("A validated joystick binding and backend are required")
        self._binding = binding
        self._backend_factory = backend_factory
        self._clock = clock
        self._state = Condition()
        self._slot = _CHECK_SLOT
        self._deadline = None
        self._next_read = 0.0
        self._stopped = False
        self._requested = False
        self._reading = False
        self._result = None

    @property
    def expired(self):
        return self._deadline is not None and self._clock() >= self._deadline

    def start(self):
        with self._state:
            if self._stopped or self._deadline is not None:
                return False
            deadline = self._clock() + CHECK_SECONDS
            if not self._slot.acquire(blocking=False):
                return False
            self._deadline = deadline
        try:
            Thread(target=self._worker, daemon=True, name="joystick-check").start()
        except Exception:
            self.stop()
            self._slot.release()
            return False
        return True

    def request_reading(self):
        with self._state:
            if (self._deadline is None or self._stopped or self.expired or self._requested
                    or self._reading or self._result is not None or self._clock() < self._next_read):
                return False
            self._requested = True
            self._state.notify()
            return True

    def take_result(self):
        """Return one (status, reading) pair, or None while there is no fresh reply."""
        with self._state:
            result, self._result = self._result, None
            return None if self.expired else result

    def stop(self):
        with self._state:
            self._stopped = True
            self._requested = False
            self._result = None
            self._state.notify_all()

    def _worker(self):
        backend = None
        try:
            while True:
                with self._state:
                    remaining = max(0.0, self._deadline - self._clock())
                    self._state.wait_for(lambda: self._stopped or self._requested, timeout=remaining)
                    if self._stopped or self.expired or not self._requested:
                        return
                    self._requested = False
                    self._reading = True
                if backend is None:
                    backend = self._backend_factory()
                with self._state:
                    if self._stopped or self.expired:
                        return
                    self._next_read = self._clock() + POLL_MS / 1000
                slot = self._binding.slot
                readings, statuses = backend.poll((slot,), enabled=True, focused=True)
                reading = readings.get(slot)
                status = statuses.get(slot)
                if (type(reading) is not JoystickReading or
                        status not in ("connected", "connected (six-axis limit; extra axes unavailable)")):
                    return
                snapshot = describe_reading(self._binding, reading)
                with self._state:
                    if self._stopped or self.expired:
                        return
                    self._result = ("reading", snapshot)
                    self._reading = False
                    self._state.notify_all()
        except Exception:
            return
        finally:
            with self._state:
                if not self._stopped and not self.expired:
                    self._result = ("unavailable", None)
                self._stopped = True
                self._requested = False
                self._reading = False
                self._state.notify_all()
            try:
                close = getattr(backend, "close", None)
                if callable(close):
                    close()
            except Exception:
                pass
            finally:
                self._slot.release()


# Signature: OpenAI-Codex_SourceCode04
