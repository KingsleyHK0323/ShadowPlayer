"""Hosted Xvfb checks for owned-canvas input paths. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

import os
from pathlib import Path
from queue import Empty, Queue
import sys
import time
from types import SimpleNamespace


EXPECTED_REPOSITORY = "KingsleyHK0323/ShadowPlayer"
EXPECTED_REF = "refs/heads/Source_Code"
CANVAS_SIZE = (480, 300)


def _hosted_x11_environment() -> bool:
    return (
        sys.platform == "linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_REPOSITORY") == EXPECTED_REPOSITORY
        and os.environ.get("GITHUB_REF") == EXPECTED_REF
        and os.environ.get("RUNNER_OS") == "Linux"
        and os.environ.get("SHADOWPLAYER_HOSTED_LINUX_INPUTS") == "1"
        and bool(os.environ.get("DISPLAY"))
        and not os.environ.get("WAYLAND_DISPLAY")
    )


class _InertJoystickBackend:
    """Keep the synthetic input path from opening any device node."""

    def poll(self, _slots, *, enabled, focused):
        return {}, {}

    def close(self):
        return None


class _SimulatedJoystickSlot:
    """Expose one selected slot to the Linux backend without opening a device."""

    def __init__(self, slot):
        self.slot = slot
        self.reading = None
        self.opened = False
        self.closed = False
        self.polls = 0

    def open_slot(self, slot):
        if slot != self.slot or self.opened:
            raise AssertionError("The Linux backend opened an unselected or repeated slot")
        self.opened = True
        return self

    def poll(self):
        if not self.opened or self.closed:
            raise AssertionError("The Linux backend polled outside the slot lifetime")
        self.polls += 1
        return self.reading

    def close(self):
        self.closed = True


class _SimulatedCanvasStream:
    """Feed one bounded in-memory event at a time to the Linux pointer reader."""

    def __init__(self, canvas_xid, source):
        self.canvas_xid = canvas_xid
        self.selected = frozenset((source,))
        self.subscribed_sources = self.selected
        self.events = Queue(maxsize=1)
        self.opened = False
        self.closed = False

    def open_canvas_pointer_stream(self, canvas_xid, selected_sources):
        if (canvas_xid != self.canvas_xid or selected_sources != self.selected
                or self.opened):
            raise AssertionError("The Linux bridge opened an unexpected canvas or source")
        self.opened = True
        return self

    def read(self, timeout):
        try:
            return self.events.get(timeout=min(timeout, 0.05))
        except Empty:
            return None

    def close(self):
        self.closed = True


def _simulated_teach_label(session):
    from shadowplayer_worker.devices.input_devices import TimedControlHistory
    from shadowplayer_worker.practice.visual_play import (
        _control_contributor_sources, _record_teach_input_evidence, _teach_sample_label,
    )

    history = TimedControlHistory()
    timestamp = time.monotonic()
    value = session.last_control_value
    sources, active = _control_contributor_sources(session.last_control_values)
    _record_teach_input_evidence(
        history, session, timestamp, value if value is not None else 0.0,
        sources, active, has_control=value is not None,
    )
    control, sources, active = history.at_snapshot(timestamp)
    return _teach_sample_label(
        SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False),
        control, sources, active, *history.teach_evidence_between(timestamp, timestamp),
    )


def _require_simulated_label(session, source, action, category):
    label = _simulated_teach_label(session)
    if (type(action) is not float or session.last_control_values != ((source, action),)
            or session.last_control_sources != frozenset((source,))
            or session.unavailable_sources
            or label != (action, category) or type(label[0]) is not float):
        raise RuntimeError("The simulated Linux input did not retain its Teach direction or source")


def _require_focus_cleanup(session):
    if (session.poll(focused=False) is not None or session.active
            or session.last_control_value is not None or session.last_control_values
            or session.last_control_sources or session.pointers.active_count
            or _simulated_teach_label(session) is not None):
        raise RuntimeError("Focus loss retained a simulated Linux input or Teach label")


def _check_simulated_joystick_teach_labels():
    from shadowplayer_worker.devices.input_devices import (
        JOYSTICK_SOURCES, InputDeviceSession, JoystickBinding, JoystickReading,
    )
    from shadowplayer_worker.devices.linux_inputs import LinuxJoystickBackend

    sources = {
        "Game controller": False, "Steering wheel": False,
        "Accelerator pedal": True, "Brake pedal": True, "Clutch pedal": True,
        "Gear shifter": False, "Flight stick": False, "Throttle lever": True,
        "Rudder pedals": False, "Arcade stick": False,
    }
    if set(sources) != set(JOYSTICK_SOURCES):
        raise RuntimeError("The simulated Linux joystick matrix does not match the settings")

    def reading(axis, buttons=0):
        return JoystickReading(
            (65535, axis, 0, 0, 0, 0), buttons,
            axis_available=(True, True, False, False, False, False),
            observed_buttons=frozenset((0, 1)), pov_available=False,
        )

    for slot, (source, unipolar) in enumerate(sources.items(), start=2):
        api = _SimulatedJoystickSlot(slot)
        binding = JoystickBinding(source, slot=slot, axis="Y")
        if binding.calibration.unipolar is not unipolar:
            raise RuntimeError("The Linux input setting used the wrong axis polarity")
        session = InputDeviceSession(joystick_backend=LinuxJoystickBackend(api=api))
        try:
            session.configure((source,), {source: binding})
            rest = 0 if unipolar else 32767
            api.reading = reading(rest)
            neutral = session.poll(focused=True)
            if neutral != 0.0:
                raise RuntimeError("The selected Linux joystick axis did not map to neutral")
            _require_simulated_label(session, source, neutral, "manual_game_controller")

            api.reading = reading(49151)
            right = session.poll(focused=True)
            low, high = (0.72, 0.74) if unipolar else (0.45, 0.47)
            if right is None or not low < right < high:
                raise RuntimeError("The selected Linux joystick axis lost its calibrated strength")
            _require_simulated_label(session, source, right, "manual_game_controller")

            # A one-way pedal uses its configured left button while the axis rests.
            api.reading = reading(rest, buttons=1) if unipolar else reading(0)
            left = session.poll(focused=True)
            if left != -1.0:
                raise RuntimeError("The selected Linux joystick mapping did not move left")
            _require_simulated_label(session, source, left, "manual_game_controller")
            _require_focus_cleanup(session)
            if not api.closed or api.polls != 3:
                raise RuntimeError("Focus loss did not close the Linux joystick slot without a poll")
        finally:
            session.stop()


def _check_simulated_pointer_teach_labels(canvas_xid, native_source, source, pressure):
    from shadowplayer_worker.devices.input_devices import InputDeviceSession, PointerInput
    from shadowplayer_worker.devices.linux_inputs import LinuxCanvasPointerBridge

    api = _SimulatedCanvasStream(canvas_xid, source)
    focused = True
    session = InputDeviceSession(joystick_backend=_InertJoystickBackend())
    session.pointer_bridge = LinuxCanvasPointerBridge(
        session.receive_pointer, lambda: focused, lambda: session.enabled_sources, api=api,
    )
    session.configure((source,))
    try:
        for phase, x, direction in (("down", 120.0, -1), ("update", 360.0, 1)):
            revision = session.pointer_revision
            api.events.put_nowait(PointerInput(native_source, 1, x, 150.0, True,
                                               pressure=pressure, phase=phase))
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                value = session.poll(
                    focused=True, canvas_handle=canvas_xid, paddle_x=240.0,
                    canvas_width=float(CANVAS_SIZE[0]),
                )
                if session.pointer_revision != revision:
                    break
                if session.unavailable_sources:
                    raise RuntimeError("The simulated Linux pointer source became unavailable")
                time.sleep(0.005)
            else:
                raise RuntimeError("The Linux pointer reader did not deliver a simulated event")
            if value != direction * 0.5 * (1.0 if pressure is None else pressure):
                raise RuntimeError("The Linux pointer did not retain its direction and strength")
            _require_simulated_label(session, source, value, "manual_pointer")

        focused = False
        _require_focus_cleanup(session)
        if session.pointer_bridge.attached or not api.closed:
            raise RuntimeError("Focus loss did not close the simulated Linux pointer stream")
    finally:
        session.stop()


def _check_simulated_touchpad_shared_canvas_labels(canvas):
    """Generate only canvas-local motion, which Tk shares between mouse and touchpad."""
    from shadowplayer_worker.devices.input_devices import SOURCE_SHARED_POINTER, InputDeviceSession

    session = InputDeviceSession(joystick_backend=_InertJoystickBackend())
    session.configure((SOURCE_SHARED_POINTER,))
    geometry = dict(canvas_handle=canvas.winfo_id(), paddle_x=240.0, canvas_width=float(CANVAS_SIZE[0]))

    def record_motion(event):
        if event.widget is canvas and event.send_event is True:
            session.record_shared_pointer(event.x, event.y)

    binding = canvas.bind("<Motion>", record_motion, add="+")
    try:
        if not binding:
            raise RuntimeError("The shared canvas motion binding was not installed")
        session.poll(focused=True, **geometry)
        if _simulated_teach_label(session) is not None:
            raise RuntimeError("An unobserved shared pointer produced a Teach label")
        for x, value in ((120, -0.5), (240, 0.0), (360, 0.5)):
            canvas.event_generate("<Motion>", x=x, y=150, sendevent=True, when="now")
            if session.poll(focused=True, **geometry) != value:
                raise RuntimeError("Simulated touchpad motion did not map through the shared Tk canvas")
            _require_simulated_label(session, SOURCE_SHARED_POINTER, value, "manual_pointer")

        _require_focus_cleanup(session)
        canvas.event_generate("<Motion>", x=360, y=150, sendevent=True, when="now")
        if session.pointers.active_count or session.last_control_values or _simulated_teach_label(session) is not None:
            raise RuntimeError("The inactive shared canvas retained a simulated touchpad movement")
    finally:
        if binding:
            canvas.unbind("<Motion>", binding)
        session.stop()


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        print("SHADOWPLAYER_LINUX_INPUTS_FAILED stage=arguments")
        return 1
    if not _hosted_x11_environment():
        print("SHADOWPLAYER_LINUX_INPUTS_FAILED stage=host_gate")
        return 1

    source_root = Path(__file__).resolve().parents[3]
    python_source = source_root / "src" / "python"
    if not python_source.is_dir():
        print("SHADOWPLAYER_LINUX_INPUTS_FAILED stage=source_path")
        return 1
    sys.path.insert(0, str(python_source))

    root = canvas = api = worker = image = bridge = session = None
    stage = "imports"
    try:
        import tkinter as tk
        import Xlib  # noqa: F401

        from shadowplayer_worker.devices.human_input import HumanInputTimeline
        from shadowplayer_worker.devices.input_devices import (
            SOURCE_SHARED_POINTER,
            SOURCE_STYLUS,
            SOURCE_TOUCHSCREEN,
            InputDeviceSession,
        )
        from shadowplayer_worker.devices.linux_inputs import LinuxCanvasPointerBridge
        from shadowplayer_worker.devices.linux_xi2 import (
            LinuxXI2CanvasApi, NoSelectedXI2Device, _negotiate_xi2,
            _register_xi2_events, _selected_xi2_devices,
        )
        from shadowplayer_worker.devices.linux_windows import LinuxWindows
        from shadowplayer_worker.practice.visual_play import (
            CanvasCaptureWorker,
            _continuous_input_evidence,
            _control_contributor_sources,
            _teach_sample_label,
        )

        stage = "owned_canvas_setup"
        api = LinuxWindows()
        root = tk.Tk(className="ShadowPlayer")
        root.title("ShadowPlayer")
        root.geometry("520x340+0+0")
        root.resizable(False, False)
        canvas = tk.Canvas(
            root, width=CANVAS_SIZE[0], height=CANVAS_SIZE[1],
            background="#123456", highlightthickness=0, borderwidth=0,
        )
        canvas.pack(anchor="nw")
        canvas.create_rectangle(10, 10, 30, 30, fill="#e04020", outline="#e04020")
        root.update_idletasks()
        root.deiconify()
        root.update()
        if api.register_application_window(root) is not True:
            print(f"SHADOWPLAYER_LINUX_REGISTRATION_DIAGNOSTIC reason={api.registration_failure()}")
            raise RuntimeError("The synthetic Tk client was not registered")

        stage = "owned_canvas_capture_worker"
        worker = CanvasCaptureWorker(capture=api.capture_canvas)
        if worker.request(canvas.winfo_id(), CANVAS_SIZE) is not True:
            raise RuntimeError("Canvas capture request was not accepted")
        deadline = time.monotonic() + 5.0
        result = None
        while time.monotonic() < deadline:
            root.update_idletasks()
            result = worker.poll()
            if result is not None:
                break
            time.sleep(0.005)
        if (result is None or result[0] != worker.generation or result[1] is None
                or result[3] is not None or result[1].size != CANVAS_SIZE
                or result[1].getpixel((15, 15)) != (224, 64, 32)
                or result[1].getpixel((40, 40)) != (18, 52, 86)):
            raise RuntimeError("The exact registered Tk canvas capture failed")
        image = result[1]

        stage = "keyboard_teach_label"
        timeline = HumanInputTimeline()
        timeline.activate()
        timestamp = time.monotonic()
        if timeline.record_key("Right", True, timestamp) is not True:
            raise RuntimeError("Synthetic keyboard press was not recorded")
        aligned = timeline.sample(timestamp + 0.01, 0.0, 0.0)
        keyboard_label = _teach_sample_label(
            aligned, None, frozenset(("Keyboard",)), frozenset(("Keyboard",)),
            0, False, 0,
        )
        if keyboard_label != (1, "manual_keyboard"):
            raise RuntimeError("The existing Teach path did not retain keyboard provenance")
        timeline.clear()

        stage = "pointer_teach_label"
        session = InputDeviceSession(joystick_backend=_InertJoystickBackend())
        session.configure((SOURCE_SHARED_POINTER,))
        session.poll(focused=True, paddle_x=240.0, canvas_width=float(CANVAS_SIZE[0]))
        session.record_shared_pointer(360.0, 150.0)
        session.poll(focused=True, paddle_x=240.0, canvas_width=float(CANVAS_SIZE[0]))
        values = tuple(session.last_control_values)
        sources, active_sources = _control_contributor_sources(values)
        directions, present = _continuous_input_evidence(values)
        aligned_pointer = SimpleNamespace(
            ambiguous_short_press_interval_skipped=False,
            action=0,
        )
        pointer_label = _teach_sample_label(
            aligned_pointer, session.last_control_value, sources, active_sources,
            directions, present, 0,
        )
        if (not pointer_label or pointer_label[1] != "manual_pointer"
                or type(pointer_label[0]) is not float or pointer_label[0] <= 0):
            raise RuntimeError("The existing Teach path did not retain pointer provenance")
        session.poll(focused=False)
        if session.active or session.last_control_values:
            raise RuntimeError("Focus loss did not clear selected pointer input")

        stage = "xi2_protocol"
        from Xlib import display
        from Xlib.ext import xinput

        # Inspect only the hosted Xvfb connection. No device names or IDs are
        # printed or retained, and no physical input is opened.
        xi_display = display.Display()
        xi_errors = []
        try:
            xi_display.set_error_handler(lambda _error, _request: xi_errors.append(True))
            opcode, version = _negotiate_xi2(xi_display, xinput, require_touch=True)
            if version[0] != 2 or version[1] < 2:
                raise RuntimeError("The hosted XInput2 version is insufficient")
            _register_xi2_events(xi_display, xinput, opcode)
            response = xi_display.xinput_query_device(xinput.AllDevices)
            devices = getattr(response, "devices", None)
            if not isinstance(devices, (tuple, list)) or not devices:
                raise RuntimeError("The hosted XInput2 device list is unavailable")
            bindings = _selected_xi2_devices(devices, frozenset((SOURCE_TOUCHSCREEN,)), xinput)
            if bindings:
                raise RuntimeError("The hosted display is not an isolated virtual input fixture")
            xi_display.sync()
            if xi_errors:
                raise RuntimeError("The hosted XInput2 protocol check failed")
        finally:
            xi_display.close()

        stage = "xi2_no_selected_device"
        xi_api = LinuxXI2CanvasApi(expected_root_xid=root.winfo_id())
        try:
            unexpected = xi_api.open_canvas_pointer_stream(canvas.winfo_id(), (SOURCE_TOUCHSCREEN,))
        except NoSelectedXI2Device:
            pass
        else:
            unexpected.close()
            raise RuntimeError("The hosted canvas unexpectedly selected a touchscreen")

        stage = "xi2_canvas_scope"
        bridge = LinuxCanvasPointerBridge(
            lambda _event: None,
            lambda: True,
            lambda: frozenset((SOURCE_TOUCHSCREEN,)),
            api=LinuxXI2CanvasApi(expected_root_xid=root.winfo_id()),
        )
        bridge.install(canvas.winfo_id(), (SOURCE_TOUCHSCREEN,))
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not bridge.attached and SOURCE_TOUCHSCREEN in bridge.unavailable_sources:
                break
            time.sleep(0.005)
        if bridge.attached or SOURCE_TOUCHSCREEN not in bridge.unavailable_sources:
            raise RuntimeError("XI2 did not fail closed for the owned canvas without a selected device")

        stage = "simulated_linux_joystick_teach"
        _check_simulated_joystick_teach_labels()

        stage = "simulated_linux_touch_teach"
        _check_simulated_pointer_teach_labels(
            canvas.winfo_id(), "touch", SOURCE_TOUCHSCREEN, None,
        )

        stage = "simulated_linux_pen_teach"
        _check_simulated_pointer_teach_labels(
            canvas.winfo_id(), "pen", SOURCE_STYLUS, 0.5,
        )

        stage = "simulated_linux_touchpad_teach"
        _check_simulated_touchpad_shared_canvas_labels(canvas)

        # OpenAI-Codex_SourceCode03: isolate the native probe from the simulated device matrix.
        stage = "direction_probe"
        integration_directory = source_root / "tests" / "python" / "integration"
        probe_modules = ("direction_probe", "direction_probe_x11")
        if (Path(__file__).resolve(strict=True).parent != integration_directory
                or integration_directory.resolve(strict=True) != integration_directory
                or any(name in sys.modules for name in probe_modules)):
            raise RuntimeError("The hosted direction probe directory is unavailable.")
        for name in probe_modules:
            source = integration_directory / f"{name}.py"
            if not source.is_file() or source.resolve(strict=True) != source:
                raise RuntimeError("A hosted direction probe module is unavailable.")
        sys.path.insert(0, str(integration_directory))
        try:
            from direction_probe import run_direction_probe
            from direction_probe_x11 import DirectionProbeX11Error, run_x11_direction_probe
        finally:
            sys.path.pop(0)
        try:
            run_x11_direction_probe(root, run_direction_probe)
        except DirectionProbeX11Error as failure:
            stage = failure.stage
            raise

        # OpenAI-Codex_SourceCode01: keep the synthetic settings dialog separate from the native probe.
        stage = "joystick_check_setup"
        import runpy

        helper = integration_directory / "verify_joystick_check.py"
        if not helper.is_file() or helper.resolve(strict=True) != helper:
            raise RuntimeError("The hosted joystick helper is unavailable")
        check = runpy.run_path(str(helper))
        stage = "joystick_check"
        try:
            check["verify_joystick_check"]()
        except check["JoystickCheckFailure"] as failure:
            stage = f"joystick_check_{failure.code}"
            raise

        print("DIRECTION_PROBE_OK action=LEFT received=1")
        print("JOYSTICK_CHECK_UI_OK synthetic=1")
        print("SHADOWPLAYER_LINUX_TOUCHPAD_TEACH_OK mode=simulated path=shared_canvas_pointer")
        print("SHADOWPLAYER_LINUX_TEACH_DEVICE_MATRIX_OK "
              "mode=simulated joystick=10 touchscreen=1 stylus=1")
        print("SHADOWPLAYER_LINUX_INPUTS_OK canvas=1 keyboard=synthetic mouse=synthetic "
              "xi2=unavailable xi2_protocol=ok xi2_reason=no_selected_device")
        return 0
    except BaseException:
        print(f"SHADOWPLAYER_LINUX_INPUTS_FAILED stage={stage}")
        return 1
    finally:
        if bridge is not None:
            try:
                bridge.uninstall()
            except Exception:
                pass
        if session is not None:
            try:
                session.stop()
            except Exception:
                pass
        if worker is not None:
            try:
                worker.invalidate()
            except Exception:
                pass
        if image is not None:
            try:
                image.close()
            except Exception:
                pass
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        if api is not None:
            api.close()


if __name__ == "__main__":
    raise SystemExit(main())

# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_DualFix05_SC04XI2
# Signature: OpenAI-Codex_SC04k
# Signature: OpenAI-Codex_SourceCode04
