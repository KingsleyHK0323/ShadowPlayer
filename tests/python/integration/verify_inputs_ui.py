"""Hosted Windows UI verification for the embedded Signal Catch input settings."""

from __future__ import annotations

from enum import Enum
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace


EXPECTED_UI_SOURCES = (
    "Keyboard",
    "Mouse / touchpad pointer",
    "Touchscreen",
    "Stylus / pen",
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

EXPECTED_JOYSTICK_SOURCES = (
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


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _require_hosted_windows() -> None:
    if __name__ != "__main__":
        raise RuntimeError("The hosted UI check must run as a standalone script")
    if len(sys.argv) != 1:
        raise RuntimeError("The hosted UI check accepts no command-line arguments")
    expected_environment = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "SHADOWPLAYER_HOSTED_UI": "1",
    }
    if sys.platform != "win32":
        raise RuntimeError("The hosted UI check requires Windows")
    if any(os.environ.get(name) != value for name, value in expected_environment.items()):
        raise RuntimeError("The hosted GitHub Windows UI gate is not enabled")


def _walk_widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from _walk_widgets(child)


def _widget_text(widget) -> str:
    try:
        return str(widget.cget("text"))
    except Exception:
        return ""


# OpenAI-Codex_SourceCode05: construct hosted diagnostics only from fixed control codes.
class _InputControl(Enum):
    TEACH_CANVAS = "teach_canvas"
    INPUT_SETTINGS_BUTTON = "input_settings_button"
    INPUT_SETTINGS_DIALOG = "input_settings_dialog"
    SETTINGS_VIEWPORT = "settings_viewport"
    SOURCE_CHECKBOX = "source_checkbox"
    APPLY_BUTTON = "apply_button"
    CANCEL_BUTTON = "cancel_button"
    CONTROLLER_MAPPING_LABEL = "controller_mapping_label"
    CONTROLLER_AXIS = "controller_axis"
    CONTROLLER_MINIMUM = "controller_minimum"
    ARCADE_MAPPING_LABEL = "arcade_mapping_label"
    ARCADE_POV = "arcade_pov"


def _find_widget(parent, predicate, control: _InputControl):
    matches = [widget for widget in _walk_widgets(parent) if predicate(widget)]
    if len(matches) != 1:
        code = "not_unique" if matches else "not_found"
        raise _InputCheckFailure(f"find_{control.value}", code, sys._getframe(1).f_lineno)
    return matches[0]


class _InputCheckFailure(Exception):
    def __init__(self, stage, code, line):
        self.stage = stage
        self.code = code
        self.line = line


def _failure_details(kind, frames):
    # OpenAI-Codex_SourceCode02: Keep source categories and failure kinds allowlisted.
    sources = {
        __name__: "inputs_harness",
        "shadowplayer_worker.practice.visual_play": "visual_play",
        "shadowplayer_worker.app.training_ui": "training_ui",
        "shadowplayer_worker.devices.input_devices": "input_devices",
    }
    error_kinds = {
        AssertionError: "assertion",
        AttributeError: "attribute_error",
        IndexError: "index_error",
        KeyError: "key_error",
        NameError: "name_error",
        RuntimeError: "runtime_error",
        TypeError: "type_error",
        ValueError: "value_error",
    }
    source, line = "inputs_harness", 1
    while frames is not None:
        frame = frames.tb_frame
        candidate = sources.get(frame.f_globals.get("__name__"))
        # OpenAI-Codex_SourceCode03: keep the assertion's call site in the safe diagnostic.
        if candidate is not None and not (
            kind is AssertionError and frame.f_code is _require.__code__
        ):
            source, line = candidate, frames.tb_lineno
        frames = frames.tb_next
    error_kind = error_kinds.get(kind, "unexpected_error")
    if kind.__module__ == "_tkinter" and kind.__name__ == "TclError":
        error_kind = "tcl_error"
    return f"{source}_{error_kind}", line


def _raise_callback_failure(callback_errors, stage):
    if callback_errors:
        code, line = callback_errors[0]
        raise _InputCheckFailure(stage, f"callback_{code}", line)


def _pump(root, callback_errors, stage) -> None:
    _raise_callback_failure(callback_errors, stage)
    root.update_idletasks()
    _raise_callback_failure(callback_errors, stage)
    root.update()
    _raise_callback_failure(callback_errors, stage)


def _require_widget_bounds(visible_widget, owner, left, top, right, bottom, *, stage):
    # Keep Tk queries short-circuited in the same order as the visibility check.
    if not visible_widget.winfo_viewable():
        code = "not_viewable"
    elif not (left >= 0):
        code = "outside_left"
    elif not (top >= 0):
        code = "outside_top"
    elif not (right <= owner.winfo_width()):
        code = "outside_right"
    elif not (bottom <= owner.winfo_height()):
        code = "outside_bottom"
    else:
        return
    raise _InputCheckFailure(stage, code, sys._getframe(2).f_lineno)


def _require_inside_dialog(widget, dialog, control: _InputControl) -> None:
    left = widget.winfo_rootx() - dialog.winfo_rootx()
    top = widget.winfo_rooty() - dialog.winfo_rooty()
    right = left + widget.winfo_width()
    bottom = top + widget.winfo_height()
    _require_widget_bounds(widget, dialog, left, top, right, bottom, stage=f"dialog_{control.value}")


def _focus_and_require_inside_viewport(root, dialog, viewport, widget, control: _InputControl,
                                       callback_errors) -> None:
    widget.focus_set()
    _pump(root, callback_errors, "settings_focus")
    if root.focus_get() is not widget:
        widget.focus_force()
        _pump(root, callback_errors, "settings_focus")
    if root.focus_get() is not widget:
        raise _InputCheckFailure(f"focus_{control.value}", "not_focused", sys._getframe(1).f_lineno)
    left = widget.winfo_rootx() - viewport.winfo_rootx()
    top = widget.winfo_rooty() - viewport.winfo_rooty()
    right = left + widget.winfo_width()
    bottom = top + widget.winfo_height()
    _require_widget_bounds(viewport, viewport, left, top, right, bottom, stage=f"viewport_{control.value}")


# OpenAI-Codex_SourceCode05: pass simulated snapshots through the real Teach sampler.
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


def _require_simulated_label(session, source, value, category) -> None:
    label = _simulated_teach_label(session)
    _require(
        session.last_control_value == value
        and session.last_control_values == ((source, value),)
        and session.last_control_sources == frozenset((source,))
        and not session.unavailable_sources
        and label == (value, category) and type(label[0]) is float,
        "An isolated simulated input did not retain its value and Teach source",
    )


def _require_simulated_focus_cleanup(session) -> None:
    _require(
        session.poll(focused=False) is None and not session.active
        and session.last_control_value is None and not session.last_control_values
        and not session.last_control_sources and not session.pointers.active_count
        and _simulated_teach_label(session) is None,
        "Focus loss retained simulated controls or a Teach label",
    )


def _unexpected_native_input(*_args, **_kwargs):
    raise AssertionError("The hosted input matrix must not construct a real WinMM reader")


def _check_simulated_winmm_teach_labels(devices, session_type) -> None:
    class SimulatedWinMM:
        def __init__(self, slot):
            self.slot = slot
            self.reading = None
            self.count_calls = 0
            self.read_slots = []

        def joy_get_num_devs(self):
            self.count_calls += 1
            return self.slot + 1

        def joy_get_pos_ex(self, slot):
            _require(slot == self.slot, "WinMM polled a slot outside the simulated selection")
            self.read_slots.append(slot)
            return self.reading

    one_way_sources = {"Accelerator pedal", "Brake pedal", "Clutch pedal", "Throttle lever"}
    for slot, source in enumerate(EXPECTED_JOYSTICK_SOURCES, start=2):
        api = SimulatedWinMM(slot)
        binding = devices.JoystickBinding(source, slot=slot, axis="Y")
        one_way = source in one_way_sources
        _require(binding.calibration.unipolar is one_way, "The default axis polarity changed")
        session = session_type(joystick_backend=devices.WinMMJoystickBackend(api=api))
        try:
            session.configure((source,), {source: binding})
            _require_simulated_focus_cleanup(session)
            _require(api.count_calls == 0 and not api.read_slots,
                     "WinMM queried a simulated slot before focus")
            rest = 0 if one_way else 32767
            # One-way pedals use their left button at rest for negative control.
            for axis, buttons, expected in (
                (rest, 0, 0.0), (65535, 0, 1.0), (0, int(one_way), -1.0),
            ):
                api.reading = devices.JoystickReading(
                    (65535, axis, 0, 0, 0, 0), buttons,
                    axis_available=(True, True, False, False, False, False),
                    observed_buttons=frozenset((0, 1)), pov_available=False,
                )
                _require(session.poll(focused=True) == expected,
                         "A simulated WinMM movement did not use its selected axis or button")
                _require_simulated_label(session, source, expected, "manual_game_controller")
            _require_simulated_focus_cleanup(session)
            _require(api.count_calls == 3 and api.read_slots == [slot] * 3,
                     "WinMM did not limit its reads to the focused selected slot")
        finally:
            session.stop()


def _check_simulated_canvas_teach_labels(devices, session, canvas, callback_errors) -> None:
    bridge = session.pointer_bridge
    cases = (
        ("mouse", devices.SOURCE_SHARED_POINTER, None),
        ("touchpad", devices.SOURCE_SHARED_POINTER, None),
        ("touch", devices.SOURCE_TOUCHSCREEN, None),
        ("pen", devices.SOURCE_STYLUS, 0.5),
    )
    for kind, source, pressure in cases:
        session.configure((source,))
        try:
            geometry = dict(canvas_handle=canvas.winfo_id(), paddle_x=240.0, canvas_width=480.0)
            session.poll(focused=True, **geometry)
            _require(bridge.attached and bridge.handle == canvas.winfo_id()
                     and bridge.enabled_sources == frozenset((source,)),
                     "The simulated bridge was not bound to its selected canvas and source")
            _require(_simulated_teach_label(session) is None,
                     "An unobserved pointer produced a Teach label")
            for phase, x, value in (
                ("down", 120, -0.5), ("update", 240, 0.0), ("update", 360, 0.5),
            ):
                if kind == "mouse":
                    canvas.event_generate("<Motion>", x=x, y=150, when="now")
                    _raise_callback_failure(callback_errors, "simulated_canvas_motion")
                else:
                    bridge.emit(devices.PointerInput(kind, 1, x, 150, True,
                                                     pressure=pressure, phase=phase))
                pointer_id = 0 if kind == "mouse" else 1
                _require((kind, pointer_id) in session.pointers._pointers,
                         "The synthetic pointer did not reach its selected canvas path")
                expected = value if pressure is None else value * pressure
                _require(session.poll(focused=True, **geometry) == expected,
                         "A simulated canvas pointer movement used the wrong direction or strength")
                _require_simulated_label(session, source, expected, "manual_pointer")
            _require_simulated_focus_cleanup(session)
            _require(not bridge.attached and not bridge.enabled_sources,
                     "Focus loss did not detach the simulated canvas pointer bridge")
        finally:
            session.stop()


def _run_hosted_ui_check() -> tuple[str, str]:
    _require_hosted_windows()

    repository_root = Path(__file__).resolve().parents[3]
    source_root = repository_root / "src" / "python"
    _require(source_root.is_dir(), "The checkout source package directory is missing")
    sys.path.insert(0, str(source_root))

    import tkinter as tk
    from tkinter import messagebox
    from shadowplayer_worker.devices import input_devices
    from shadowplayer_worker.practice import visual_play

    _require(tuple(input_devices.SUPPORTED_SOURCES) == EXPECTED_UI_SOURCES,
             "The input settings UI source list changed")
    _require(tuple(input_devices.JOYSTICK_SOURCES) == EXPECTED_JOYSTICK_SOURCES,
             "The joystick input source list changed")
    semantic_paths = (
        "Keyboard",
        "Mouse",
        "Touchpad",
        "Touchscreen",
        "Stylus / pen",
        *EXPECTED_JOYSTICK_SOURCES,
    )
    _require(len(semantic_paths) == 15 and len(set(semantic_paths)) == 15,
             "The fifteen semantic input paths are incomplete")
    _require(EXPECTED_UI_SOURCES.count("Mouse / touchpad pointer") == 1,
             "Mouse and touchpad must share one settings checkbox")

    original_input_session = input_devices.InputDeviceSession
    session_instances = []

    class SyntheticJoystickBackend:
        def __init__(self):
            self.poll_calls = []

        def poll(self, slots, *, enabled: bool, focused: bool):
            _require(enabled is True and focused is True,
                     "The app did not request focused, enabled synthetic input")
            selected_slots = tuple(slots)
            self.poll_calls.append(selected_slots)
            reading = input_devices.JoystickReading(
                (65535, 32767, 32767, 32767, 32767, 32767), 0,
            )
            return (
                {slot: reading for slot in selected_slots},
                {slot: "connected" for slot in selected_slots},
            )

    class RecordingInputDeviceSession(original_input_session):
        def __init__(self):
            self.synthetic_backend = SyntheticJoystickBackend()
            super().__init__(joystick_backend=self.synthetic_backend)
            session_instances.append(self)

    class SyntheticPointerBridge:
        def __init__(self, on_event, get_focus, get_enabled_sources):
            self.on_event = on_event
            self.get_focus = get_focus
            self.get_enabled_sources = get_enabled_sources
            self.enabled_sources = frozenset()
            self.handle = None
            self.attached = False

        def install(self, hwnd: int, enabled_sources=None):
            self.handle = hwnd
            self.enabled_sources = frozenset(enabled_sources or ())
            self.attached = True
            return "Synthetic canvas pointer bridge enabled."

        def emit(self, event):
            source_for_event = {
                "touchpad": input_devices.SOURCE_SHARED_POINTER,
                "touch": input_devices.SOURCE_TOUCHSCREEN,
                "pen": input_devices.SOURCE_STYLUS,
                "mouse": input_devices.SOURCE_SHARED_POINTER,
            }
            selected_source = source_for_event.get(event.source)
            if (self.attached and self.get_focus()
                    and selected_source in self.enabled_sources):
                self.on_event(event)

        def uninstall(self):
            self.attached = False
            self.enabled_sources = frozenset()
            return True

    capture_requested = False

    class SyntheticCanvasCaptureWorker:
        def __init__(self, *, capture=None):
            _require(capture is None, "The input UI check must not use a capture adapter")
            self.generation = 0
            self.busy = False
            self._closed = False

        def invalidate(self):
            self.generation += 1
            self.busy = False

        def request(self, _canvas_handle, expected_size=None):
            nonlocal capture_requested
            capture_requested = True
            raise AssertionError("The input UI check must not request a screen capture")

        def poll(self):
            return None

        # OpenAI-Codex_SourceCode04: invalidate the synthetic worker only once.
        def close(self):
            if not self._closed:
                self._closed = True
                self.invalidate()

        def _close_frame(self, _frame):
            return None

    root = tk.Tk()
    root.title("ShadowPlayer hosted input UI check")
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    root_width = max(320, min(1680, screen_width - 48))
    root_height = max(320, min(1000, screen_height - 80))
    root.geometry(f"{root_width}x{root_height}+0+0")
    callback_errors = []

    def report_callback_exception(kind, _value, frames):
        if not callback_errors:
            callback_errors.append(_failure_details(kind, frames))

    root.report_callback_exception = report_callback_exception
    python_version = ".".join(str(part) for part in sys.version_info[:3])
    tk_version = str(root.tk.call("info", "patchlevel"))
    host = tk.Frame(root)
    host.pack(fill="both", expand=True)
    controller = None

    try:
        with (
            mock_patch(input_devices, "InputDeviceSession", RecordingInputDeviceSession),
            mock_patch(input_devices, "Win32CanvasPointerBridge", SyntheticPointerBridge),
            mock_patch(input_devices, "WinMMJoystickApi", _unexpected_native_input),
            mock_patch(visual_play, "CanvasCaptureWorker", SyntheticCanvasCaptureWorker),
            mock_patch(messagebox, "showerror", _unexpected_messagebox),
            mock_patch(messagebox, "showinfo", _unexpected_messagebox),
            mock_patch(messagebox, "showwarning", _unexpected_messagebox),
            mock_patch(messagebox, "askokcancel", _unexpected_messagebox),
            mock_patch(messagebox, "askquestion", _unexpected_messagebox),
            mock_patch(messagebox, "askretrycancel", _unexpected_messagebox),
            mock_patch(messagebox, "askyesno", _unexpected_messagebox),
            mock_patch(messagebox, "askyesnocancel", _unexpected_messagebox),
        ):
            controller = visual_play.main(parent=host, embedded_mode="Teach")
            _require(controller is not None, "Embedded Teach did not return its controller")
            _pump(root, callback_errors, "embedded_teach")
            _require(len(session_instances) == 1,
                     "Embedded Teach did not create exactly one input session")
            session = session_instances[0]

            canvas = _find_widget(
                root, lambda widget: widget.winfo_class() == "Canvas", _InputControl.TEACH_CANVAS,
            )
            _require(canvas.winfo_viewable(), "The embedded Teach canvas is not mapped")
            key_press_binding = canvas.bind("<KeyPress>")
            key_release_binding = canvas.bind("<KeyRelease>")
            _require(bool(key_press_binding) and bool(key_release_binding),
                     "Keyboard input is not bound to the embedded Teach canvas")
            key_events = []
            canvas.bind("<KeyPress>", lambda event: key_events.append(event.keysym), add="+")
            canvas.bind("<KeyRelease>", lambda event: key_events.append(event.keysym), add="+")

            settings_button = _find_widget(
                root,
                lambda widget: widget.winfo_class() == "Button"
                and _widget_text(widget) == "Input device settings…",
                _InputControl.INPUT_SETTINGS_BUTTON,
            )
            _require(settings_button.winfo_viewable(),
                     "The Input device settings button is not mapped")

            def open_settings():
                settings_button.invoke()
                _pump(root, callback_errors, "settings_open")
                dialog = _find_widget(
                    root,
                    lambda widget: widget.winfo_class() == "Toplevel"
                    and widget.title() == "Teach input devices · this session only",
                    _InputControl.INPUT_SETTINGS_DIALOG,
                )
                _require(dialog.winfo_viewable(), "The input settings dialog is not mapped")
                return dialog

            def settings_viewport(dialog):
                return _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "Canvas",
                    _InputControl.SETTINGS_VIEWPORT,
                )

            def resize_dialog_for_small_screen(dialog):
                available_width = max(1, screen_width - 32)
                available_height = max(1, screen_height - 64)
                small_width = min(
                    850, max(min(760, available_width), screen_width - 48),
                )
                small_height = min(
                    540, max(min(480, available_height), screen_height - 80),
                )
                dialog.geometry(f"{small_width}x{small_height}+0+0")
                _pump(root, callback_errors, "settings_resize")
                _require(
                    dialog.winfo_width() == small_width
                    and dialog.winfo_height() == small_height,
                    "The input dialog did not fit the small-screen test size",
                )
                viewport = settings_viewport(dialog)
                bounds = viewport.bbox("all")
                _require(bounds is not None,
                         "The small-screen dialog did not create a settings viewport")
                _require(
                    bounds[2] - bounds[0] > viewport.winfo_width()
                    or bounds[3] - bounds[1] > viewport.winfo_height(),
                    "The small-screen dialog did not exercise its scrollable settings area",
                )

            def source_buttons(dialog):
                found = {}
                viewport = settings_viewport(dialog)
                for widget in _walk_widgets(dialog):
                    if widget.winfo_class() != "TCheckbutton":
                        continue
                    label = _widget_text(widget)
                    if label in EXPECTED_UI_SOURCES:
                        _require(label not in found, f"Duplicate input checkbox for {label}")
                        _focus_and_require_inside_viewport(
                            root, dialog, viewport, widget,
                            _InputControl.SOURCE_CHECKBOX, callback_errors,
                        )
                        found[label] = widget
                _require(set(found) == set(EXPECTED_UI_SOURCES),
                         "One or more input source checkboxes are missing")
                return found

            def set_selected(widget, selected: bool):
                if bool(widget.instate(("selected",))) != selected:
                    widget.invoke()

            def dialog_button(dialog, label, control):
                button = _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TButton"
                    and _widget_text(widget) == label,
                    control,
                )
                _require_inside_dialog(button, dialog, control)
                return button

            def controller_axis_widget(dialog):
                source_label = _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TLabel"
                    and _widget_text(widget) == "Game controller",
                    _InputControl.CONTROLLER_MAPPING_LABEL,
                )
                row = int(source_label.grid_info()["row"])
                axis_widget = _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TCombobox"
                    and widget.master is source_label.master
                    and int(widget.grid_info().get("row", -1)) == row
                    and int(widget.grid_info().get("column", -1)) == 2,
                    _InputControl.CONTROLLER_AXIS,
                )
                return axis_widget

            def controller_minimum_field(dialog, axis_widget):
                row = int(axis_widget.grid_info()["row"])
                return _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TEntry"
                    and widget.master is axis_widget.master
                    and int(widget.grid_info().get("row", -1)) == row
                    and int(widget.grid_info().get("column", -1)) == 3,
                    _InputControl.CONTROLLER_MINIMUM,
                )

            def farthest_mapping_control(dialog):
                source_label = _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TLabel"
                    and _widget_text(widget) == "Arcade stick",
                    _InputControl.ARCADE_MAPPING_LABEL,
                )
                row = int(source_label.grid_info()["row"])
                return _find_widget(
                    dialog,
                    lambda widget: widget.winfo_class() == "TCheckbutton"
                    and widget.master is source_label.master
                    and int(widget.grid_info().get("row", -1)) == row
                    and int(widget.grid_info().get("column", -1)) == 12,
                    _InputControl.ARCADE_POV,
                )

            first_dialog = open_settings()
            resize_dialog_for_small_screen(first_dialog)
            first_sources = source_buttons(first_dialog)
            initial_selection = {
                label for label, widget in first_sources.items()
                if widget.instate(("selected",))
            }
            _require(initial_selection == {input_devices.SOURCE_KEYBOARD},
                     "The initial input selection is not keyboard only")
            for label, widget in first_sources.items():
                set_selected(widget, True)
            axis_widget = controller_axis_widget(first_dialog)
            viewport = settings_viewport(first_dialog)
            _focus_and_require_inside_viewport(
                root, first_dialog, viewport, axis_widget,
                _InputControl.CONTROLLER_AXIS, callback_errors,
            )
            raw_axis_values = axis_widget.cget("values")
            axis_values = (
                tuple(raw_axis_values.split())
                if isinstance(raw_axis_values, str) else tuple(raw_axis_values)
            )
            _require("Y" in axis_values, "The axis selector does not offer the Y axis")
            axis_widget.current(axis_values.index("Y"))
            minimum = controller_minimum_field(first_dialog, axis_widget)
            _focus_and_require_inside_viewport(
                root, first_dialog, viewport, minimum,
                _InputControl.CONTROLLER_MINIMUM, callback_errors,
            )
            _require(minimum.get() == "0", "The initial minimum calibration is incorrect")
            minimum.delete(0, "end")
            minimum.insert(0, "100")
            farthest = farthest_mapping_control(first_dialog)
            _focus_and_require_inside_viewport(
                root, first_dialog, viewport, farthest,
                _InputControl.ARCADE_POV, callback_errors,
            )
            dialog_button(first_dialog, "Apply", _InputControl.APPLY_BUTTON).invoke()
            _pump(root, callback_errors, "settings_apply")

            selected_inputs = frozenset(EXPECTED_UI_SOURCES)
            _require(session.enabled_sources == selected_inputs,
                     "Apply did not save all selected input sources for this session")
            _require(session.bindings["Game controller"].axis == "Y",
                     "Apply did not save the chosen Game controller axis")
            _require(session.bindings["Game controller"].calibration.minimum == 100,
                     "Apply did not save the edited Game controller minimum")
            applied_bindings = dict(session.bindings)

            second_dialog = open_settings()
            resize_dialog_for_small_screen(second_dialog)
            second_sources = source_buttons(second_dialog)
            _require(
                {label for label, widget in second_sources.items()
                 if widget.instate(("selected",))} == set(EXPECTED_UI_SOURCES),
                "Reopened settings did not show the applied input selections",
            )
            second_axis = controller_axis_widget(second_dialog)
            second_viewport = settings_viewport(second_dialog)
            _focus_and_require_inside_viewport(
                root, second_dialog, second_viewport, second_axis,
                _InputControl.CONTROLLER_AXIS, callback_errors,
            )
            _require(second_axis.get() == "Y",
                     "Reopened settings did not show the applied axis mapping")
            set_selected(second_sources[input_devices.SOURCE_SHARED_POINTER], False)
            second_axis.current(axis_values.index("X"))
            second_minimum = controller_minimum_field(second_dialog, second_axis)
            _focus_and_require_inside_viewport(
                root, second_dialog, second_viewport, second_minimum,
                _InputControl.CONTROLLER_MINIMUM, callback_errors,
            )
            _require(second_minimum.get() == "100",
                     "Reopened settings did not show the applied minimum calibration")
            second_minimum.delete(0, "end")
            second_minimum.insert(0, "200")
            dialog_button(second_dialog, "Cancel", _InputControl.CANCEL_BUTTON).invoke()
            _pump(root, callback_errors, "settings_cancel")
            _require(session.enabled_sources == selected_inputs,
                     "Cancel changed the saved input source selection")
            _require(session.bindings == applied_bindings,
                     "Cancel changed the saved joystick mappings")

            third_dialog = open_settings()
            third_sources = source_buttons(third_dialog)
            _require(
                {label for label, widget in third_sources.items()
                 if widget.instate(("selected",))} == set(EXPECTED_UI_SOURCES),
                "Cancelled edits changed the next settings view",
            )
            third_axis = controller_axis_widget(third_dialog)
            _focus_and_require_inside_viewport(
                root, third_dialog, settings_viewport(third_dialog), third_axis,
                _InputControl.CONTROLLER_AXIS, callback_errors,
            )
            _require(third_axis.get() == "Y",
                     "Cancelled axis edits changed the saved mapping")
            _require(controller_minimum_field(third_dialog, third_axis).get() == "100",
                     "Cancelled minimum edits changed the saved calibration")
            third_sources["Steering wheel"].invoke()
            dialog_button(third_dialog, "Apply", _InputControl.APPLY_BUTTON).invoke()
            _pump(root, callback_errors, "settings_apply")
            disabled_inputs = selected_inputs - {"Steering wheel"}
            _require(session.enabled_sources == disabled_inputs,
                     "Apply did not disable the deselected steering wheel source")

            canvas.focus_set()
            _pump(root, callback_errors, "canvas_focus")
            if root.focus_get() is not canvas:
                canvas.focus_force()
                _pump(root, callback_errors, "canvas_focus")
            _require(root.focus_get() is canvas,
                     "The test could not focus its own embedded Teach canvas")
            session.poll(
                focused=True, canvas_handle=canvas.winfo_id(),
                paddle_x=240, canvas_width=480,
            )
            expected_disabled_poll = frozenset(EXPECTED_JOYSTICK_SOURCES) - {"Steering wheel"}
            _require(session.last_control_sources == expected_disabled_poll,
                     "The disabled source remained active or a selected source was lost")

            fourth_dialog = open_settings()
            fourth_sources = source_buttons(fourth_dialog)
            _require(not fourth_sources["Steering wheel"].instate(("selected",)),
                     "The disabled steering wheel source was not shown as off")
            set_selected(fourth_sources["Steering wheel"], True)
            dialog_button(fourth_dialog, "Apply", _InputControl.APPLY_BUTTON).invoke()
            _pump(root, callback_errors, "settings_apply")
            _require(session.enabled_sources == selected_inputs,
                     "The steering wheel source could not be enabled again")

            canvas.focus_set()
            _pump(root, callback_errors, "canvas_focus")
            if root.focus_get() is not canvas:
                canvas.focus_force()
                _pump(root, callback_errors, "canvas_focus")
            _require(root.focus_get() is canvas,
                     "The test could not focus its own embedded Teach canvas")
            session.poll(
                focused=True, canvas_handle=canvas.winfo_id(),
                paddle_x=240, canvas_width=480,
            )
            _require(bool(session.synthetic_backend.poll_calls),
                     "The synthetic controller backend was not polled")
            _require(session.last_control_sources == frozenset(EXPECTED_JOYSTICK_SOURCES),
                     "One or more simulated controller source paths were not recorded")
            pointer_bridge = session.pointer_bridge
            _require(pointer_bridge.attached,
                     "The fake canvas pointer adapter was not installed")

            canvas.event_generate("<KeyPress>", keysym="Right", when="now")
            canvas.event_generate("<KeyRelease>", keysym="Right", when="now")
            _pump(root, callback_errors, "canvas_keyboard")
            _require(key_events == ["Right", "Right"],
                     "The synthetic keyboard path did not reach the Teach canvas")

            canvas.event_generate("<Motion>", x=420, y=200, when="now")
            _pump(root, callback_errors, "canvas_pointer")
            _require(("mouse", 0) in session.pointers._pointers,
                     "Canvas mouse motion did not reach the shared pointer input path")

            pointer_bridge.emit(input_devices.PointerInput(
                "touchpad", 1, 400.0, 190.0, True,
            ))
            _require(("touchpad", 1) in session.pointers._pointers
                     and ("mouse", 0) not in session.pointers._pointers,
                     "The touchpad path was not distinct from the mouse motion path")
            pointer_bridge.emit(input_devices.PointerInput(
                "touch", 2, 360.0, 180.0, True,
            ))
            pointer_bridge.emit(input_devices.PointerInput(
                "pen", 3, 340.0, 170.0, True,
            ))
            _require(("touch", 2) in session.pointers._pointers,
                     "The touchscreen path did not reach the input session")
            _require(("pen", 3) in session.pointers._pointers,
                     "The stylus path did not reach the input session")
            _require(
                {source for source, _value in session.last_control_values}
                >= set(EXPECTED_JOYSTICK_SOURCES)
                | {
                    input_devices.SOURCE_SHARED_POINTER,
                    input_devices.SOURCE_TOUCHSCREEN,
                    input_devices.SOURCE_STYLUS,
                },
                "One or more synthetic input categories were absent from the active snapshot",
            )
            _pump(root, callback_errors, "canvas_pointer")
            _require(root.focus_get() is canvas, "The hosted Teach canvas lost focus before the matrix")
            _check_simulated_winmm_teach_labels(input_devices, original_input_session)
            _check_simulated_canvas_teach_labels(input_devices, session, canvas, callback_errors)
    finally:
        for session in session_instances:
            session.stop()
        try:
            root.destroy()
        except tk.TclError:
            pass
    _raise_callback_failure(callback_errors, "cleanup")
    _require(not capture_requested, "The input UI check requested a screen capture")
    return python_version, tk_version


def mock_patch(target, name: str, replacement):
    from unittest.mock import patch

    return patch.object(target, name, replacement)


def _unexpected_messagebox(*_args, **_kwargs):
    raise AssertionError("The hosted input settings flow opened an unexpected dialog")


def _check_hosted_direction():
    # OpenAI-Codex_SourceCode05: keep isolated-mode imports in the verified checkout.
    import stat

    try:
        checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        integration = checkout / "tests" / "python" / "integration"
        if (Path(__file__).resolve(strict=True) != integration / "verify_inputs_ui.py"
                or integration.resolve(strict=True) != integration):
            raise RuntimeError("Invalid hosted integration directory")
        for name in ("direction_probe", "direction_probe_windows"):
            helper = integration / f"{name}.py"
            metadata = helper.stat(follow_symlinks=False)
            if (not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or helper.resolve(strict=True) != helper or name in sys.modules):
                raise RuntimeError("Invalid hosted direction helper")

        sys.path.insert(0, str(integration))
        try:
            import direction_probe
            import direction_probe_windows
        finally:
            sys.path.remove(str(integration))
        if (Path(direction_probe.__file__) != integration / "direction_probe.py"
                or Path(direction_probe_windows.__file__) != integration / "direction_probe_windows.py"):
            raise RuntimeError("Unexpected hosted direction helper")
    except Exception:
        raise _InputCheckFailure(
            "direction_probe", "setup_failed", sys._getframe().f_lineno,
        ) from None

    try:
        direction_probe_windows.run_windows_direction_probe(direction_probe.run_direction_probe)
    except direction_probe_windows.DirectionProbeFailure as failure:
        phase = failure.args[0] if len(failure.args) == 1 else None
        # OpenAI-Codex_SourceCode04: only forward named receiver and ownership checkpoints.
        if phase not in (
            "setup", "child_startup", "child_stdio", "child_win32", "child_register", "child_create",
            "child_show", "child_queue", "child_input", "child_lifecycle", "child_protocol", "child_teardown",
            "child_q_hwnd", "child_q_thread", "child_q_limit", "child_q_reg",
            "handshake", "pid_hwnd", "identity", "rediscovery", "focus", "visibility", "dispatch", "receipt",
            "dispatch_app_focus", "dispatch_focus_denied", "dispatch_target_focus",
            "dispatch_expired", "dispatch_context", "dispatch_replay", "dispatch_busy",
            "dispatch_api", "dispatch_partial", "dispatch_unverified",
            "shutdown",
        ):
            phase = "setup"
        raise _InputCheckFailure(
            f"direction_probe_{phase}", "win32_probe_failed", sys._getframe().f_lineno,
        ) from None
    except Exception:
        raise _InputCheckFailure(
            "direction_probe", "win32_probe_failed", sys._getframe().f_lineno,
        ) from None


def _check_hosted_joystick():
    # OpenAI-Codex_SourceCode01: load only the named helper from the owned checkout under -I.
    import runpy
    import stat

    try:
        checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        integration = checkout / "tests" / "python" / "integration"
        helper = integration / "verify_joystick_check.py"
        metadata = helper.stat(follow_symlinks=False)
        if (Path(__file__).resolve(strict=True) != integration / "verify_inputs_ui.py"
                or integration.resolve(strict=True) != integration
                or helper.resolve(strict=True) != helper or not stat.S_ISREG(metadata.st_mode)
                or metadata.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise RuntimeError("Invalid hosted joystick helper")
        check = runpy.run_path(str(helper))
    except Exception:
        raise _InputCheckFailure("joystick_check", "setup_failed", sys._getframe().f_lineno) from None

    try:
        check["verify_joystick_check"]()
    except check["JoystickCheckFailure"] as failure:
        raise _InputCheckFailure("joystick_check", failure.code, sys._getframe().f_lineno) from None
    except Exception:
        raise _InputCheckFailure("joystick_check", "unexpected_error", sys._getframe().f_lineno) from None


def _main() -> int:
    try:
        python_version, tk_version = _run_hosted_ui_check()
        _check_hosted_direction()
        _check_hosted_joystick()
    except _InputCheckFailure as failure:
        print(f"INPUTS_UI_FAIL stage={failure.stage} code={failure.code} line={failure.line}", file=sys.stderr)
        return 1
    except Exception as error:
        code, line = _failure_details(type(error), error.__traceback__)
        print(f"INPUTS_UI_FAIL stage=harness code={code} line={line}", file=sys.stderr)
        return 1
    print("DIRECTION_PROBE_OK action=LEFT received=1")
    print(f"PYTHON_TK={python_version},{tk_version}")
    print("INPUTS_UI_CHECK stage=simulated_teach "
          f"code=joystick10_pointer4_shared_mouse_touchpad line={sys._getframe().f_lineno}")
    print("JOYSTICK_CHECK_UI_OK synthetic=1")
    print("INPUTS_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())


# Signature: OpenAI-Codex_SourceCode02
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SourceCode04
