"""Hosted Xvfb checks for owned-canvas input paths. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

import os
from pathlib import Path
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
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_DualFix05_SC04XI2
