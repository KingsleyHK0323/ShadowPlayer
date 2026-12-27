"""Hosted Tk acceptance for the isolated Teach joystick check. OpenAI-Codex_SourceCode01."""

from threading import Lock
from time import monotonic
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch


class JoystickCheckFailure(RuntimeError):
    """Expose only a fixed checkpoint to the platform driver."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise JoystickCheckFailure(code)


def _widgets(parent):
    for widget in parent.winfo_children():
        yield widget
        yield from _widgets(widget)


def _one(widgets, predicate, code):
    matches = [widget for widget in widgets if predicate(widget)]
    _require(len(matches) == 1, code)
    return matches[0]


def _text(widget):
    variable = widget.cget("textvariable")
    return str(widget.getvar(variable)) if variable else str(widget.cget("text"))


def _wait(root, deadline, condition, code):
    """Let Tk process actual events and due timers without sleeping the driver."""
    signal = tk.BooleanVar(master=root)
    while monotonic() < deadline:
        if condition():
            return
        root.after(10, signal.set, True)
        root.wait_variable(signal)
    _require(condition(), code)


def _focus(root, deadline, widget):
    widget.focus_set()
    if root.focus_get() is not widget:
        # Focus only a widget in this hosted check's own temporary dialog.
        widget.focus_force()
    _wait(root, deadline, lambda: root.focus_get() is widget, "focus")


def _visible_in_viewport(widget, viewport, *, height=None):
    if not widget.winfo_viewable() or not viewport.winfo_viewable():
        return False
    width = widget.winfo_width()
    actual_height = widget.winfo_height()
    height = actual_height if height is None else height
    left, top = viewport.winfo_rootx(), viewport.winfo_rooty()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    return (1 < width and 1 < height <= actual_height
            and left <= x and x + width <= left + viewport.winfo_width()
            and top <= y and y + height <= top + viewport.winfo_height())


def _first_line_height(label):
    font = label.cget("font") or ttk.Style(label).lookup(label.cget("style") or "TLabel", "font")
    return label.tk.getint(label.tk.call("font", "metrics", font or "TkDefaultFont", "-linespace"))


def _row(dialog, caption):
    label = _one(
        _widgets(dialog),
        lambda widget: widget.winfo_class() == "TLabel" and _text(widget) == caption
        and widget.winfo_manager() == "grid" and int(widget.grid_info()["column"]) == 0,
        "mapping_label",
    )
    row = int(label.grid_info()["row"])
    controls = {
        int(widget.grid_info()["column"]): widget for widget in label.master.winfo_children()
        if widget.winfo_manager() == "grid" and int(widget.grid_info()["row"]) == row
        and widget.winfo_class() in ("TSpinbox", "TCombobox", "TEntry", "TCheckbutton")
    }
    _require(set(controls) == set(range(1, 13)), "mapping_controls")
    return controls


class _SyntheticJoystick:
    """One in-memory device; never touches Tk or a native device from its worker."""

    def __init__(self, slot, reading):
        self._lock = Lock()
        self._slot = slot
        self._reading = reading
        self._opened = 0
        self._closed = 0
        self._polls = []

    def open(self):
        with self._lock:
            self._opened += 1
        return self

    def replace_reading(self, reading):
        with self._lock:
            self._reading = reading

    def snapshot(self):
        with self._lock:
            return self._opened, self._closed, tuple(self._polls)

    def poll(self, slots, *, enabled, focused):
        with self._lock:
            valid = (tuple(slots) == (self._slot,) and enabled is True and focused is True
                     and self._opened == 1 and self._closed == 0)
            self._polls.append(valid)
            if not valid:
                raise AssertionError("Unexpected synthetic joystick poll")
            return {self._slot: self._reading}, {self._slot: "connected"}

    def close(self):
        with self._lock:
            self._closed += 1


def verify_joystick_check():
    """Use the production dialog and one explicitly selected synthetic joystick."""
    from shadowplayer_worker.app import display_language, joystick_check_ui
    from shadowplayer_worker.app.training_ui import training_text
    from shadowplayer_worker.devices.input_devices import (
        JOYSTICK_SOURCES, POV_CENTERED, JoystickReading, SUPPORTED_SOURCES,
    )
    from shadowplayer_worker.learning.play_style import PlayStyle
    from shadowplayer_worker.practice import visual_play

    _require(display_language.current() == "en-US", "locale")
    source = training_text("Game controller")
    slot = 3
    center = 10000

    def reading(raw, buttons=0, *, known=True, observed=frozenset((0, 1)), pov=None):
        axes = None if known is None else (False, known, False, False, False, False)
        return JoystickReading(
            (0, raw, 0, 0, 0, 0), buttons, pov=POV_CENTERED if pov is None else pov,
            axis_available=axes, observed_buttons=observed, pov_available=pov is not None,
        )

    device = _SyntheticJoystick(slot, reading(center, pov=POV_CENTERED))
    policy = PlayStyle()
    for index in range(policy.MIN_SAMPLES):
        policy.record(float(index), 20.0, 20.0, -1 if index % 2 else 1)
    _require(policy.train(), "synthetic_model")
    original_policy = policy.recorded_samples(), policy.trained_samples(), policy.teach_quality
    published = []

    root = tk.Tk()
    callback_errors = []
    root.report_callback_exception = lambda *_args: callback_errors.append(True)
    try:
        root.geometry("800x560+0+0")
        host = tk.Frame(root)
        host.pack(fill="both", expand=True)
        with patch.object(joystick_check_ui, "make_joystick_check_backend", device.open):
            controller = visual_play.main(
                parent=host, policy=policy, embedded_mode="Teach",
                demonstration_changed=lambda *_args, **_kwargs: published.append(True),
                supplement_finished=lambda *_args, **_kwargs: published.append(True),
            )
            deadline = monotonic() + 5.0
            settings = _one(
                _widgets(host),
                lambda widget: widget.winfo_class() == "Button"
                and _text(widget) == training_text("Input device settings…"),
                "settings_button",
            )
            _wait(root, deadline, settings.winfo_viewable, "teach_view")

            def open_settings():
                settings.invoke()
                dialog = _one(
                    root.winfo_children(),
                    lambda widget: widget.winfo_class() == "Toplevel"
                    and widget.title() == training_text("Teach input devices · this session only"),
                    "settings_dialog",
                )
                dialog.geometry(
                    f"{min(850, dialog.winfo_screenwidth())}x{min(540, dialog.winfo_screenheight())}+0+0"
                )
                _wait(root, deadline,
                      lambda: dialog.winfo_viewable() and dialog.grab_current() is dialog, "dialog_view")
                return dialog

            captions = {training_text(name) for name in SUPPORTED_SOURCES}

            def draft(dialog):
                flags = {
                    _text(widget): widget for widget in _widgets(dialog)
                    if widget.winfo_class() == "TCheckbutton" and _text(widget) in captions
                }
                _require(set(flags) == captions, "draft_sources")
                rows = tuple(_row(dialog, training_text(name)) for name in JOYSTICK_SOURCES)
                values = tuple(
                    tuple(widget.instate(("selected",)) if widget.winfo_class() == "TCheckbutton"
                          else widget.get() for _column, widget in sorted(row.items()))
                    for row in rows
                )
                return flags, (tuple(sorted(name for name, widget in flags.items()
                                            if widget.instate(("selected",)))), values)

            dialog = open_settings()
            flags, original_draft = draft(dialog)
            check = _one(
                _widgets(dialog), lambda widget: widget.winfo_name() == "joystick_check",
                "check_panel",
            )

            def control(name):
                return _one(
                    check.winfo_children(),
                    lambda widget: widget.winfo_name() == f"joystick_check_{name}",
                    f"check_{name}",
                )

            selector, start, stop, status, display = (
                control(name) for name in ("source", "start", "stop", "status", "reading")
            )
            _require(selector.winfo_class() == "TCombobox" and selector.instate(("readonly",)),
                     "source_selector")
            _require(selector.get() == "" and not selector.cget("values")
                     and start.instate(("disabled",)), "initial_selection")
            empty_reading = _text(display)
            viewport = _one(_widgets(dialog), lambda widget: widget.winfo_class() == "Canvas",
                            "settings_viewport")
            flags[source].invoke()
            mapping = _row(dialog, source)
            for column, value in ((1, slot), (3, 1000), (4, center), (5, 28000), (6, 0)):
                mapping[column].delete(0, "end")
                mapping[column].insert(0, str(value))
            mapping[2].set("Y")
            _wait(root, deadline,
                  lambda: tuple(root.tk.splitlist(selector.cget("values"))) == (source,), "enabled_source")
            _require(selector.get() == "" and device.snapshot() == (0, 0, ()), "no_implicit_start")
            _focus(root, deadline, selector)
            selector.current(0)
            selector.event_generate("<<ComboboxSelected>>", when="tail")
            _focus(root, deadline, start)
            _wait(root, deadline, lambda: start.instate(("!disabled",)), "explicit_start")
            _require(device.snapshot() == (0, 0, ()), "pre_start_read")
            start.invoke()

            _wait(root, deadline, lambda: root.focus_get() is stop, "diagnostic_focus")
            _require(_text(status) == "Reading the selected slot…" and stop.instate(("!disabled",)),
                     "running")
            slot_line = f"{source} · Slot {slot}"
            neutral = (
                slot_line, "Axis Y · Raw 10000 → calibrated 0",
                "Left button 0 · Released", "Right button 1 · Released", "POV hat · Neutral",
                "No opposing directions in the observed controls.",
            )
            _wait(root, deadline, lambda: tuple(_text(display).splitlines()) == neutral, "neutral_reading")
            line_height = _first_line_height(display)
            _wait(root, deadline, lambda: _visible_in_viewport(stop, viewport)
                  and _visible_in_viewport(display, viewport, height=line_height + 2),
                  "stop_or_reading_clipped")
            scenarios = (
                ("calibrated_reading", reading(19000, buttons=1, pov=9000), (
                    slot_line, "Axis Y · Raw 19000 → calibrated 0.5",
                    "Left button 0 · Pressed", "Right button 1 · Released", "POV hat · 90°",
                    "Opposing directions detected.",
                )),
                ("unknown_reading", reading(0, buttons=3, known=None, observed=None), (
                    slot_line, "Axis Y · Unknown", "Left button 0 · Unknown",
                    "Right button 1 · Unknown", "POV hat · Not observed",
                    "No opposing directions in the observed controls.",
                )),
                ("unobserved_reading", reading(0, known=False, observed=frozenset((0,))), (
                    slot_line, "Axis Y · Not observed", "Left button 0 · Released",
                    "Right button 1 · Not observed", "POV hat · Not observed",
                    "No opposing directions in the observed controls.",
                )),
            )
            for code, next_reading, expected in scenarios:
                device.replace_reading(next_reading)
                _wait(root, deadline, lambda: tuple(_text(display).splitlines()) == expected, code)
            opened, closed, polls = device.snapshot()
            _require(opened == 1 and closed == 0 and len(polls) >= 4
                     and all(polls), "selected_slot")

            cancel = _one(
                _widgets(dialog),
                lambda widget: widget.winfo_class() == "TButton"
                and _text(widget) == training_text("Cancel"),
                "cancel_button",
            )
            _focus(root, deadline, cancel)
            _wait(root, deadline, lambda: device.snapshot()[1] == 1
                  and _text(display) == empty_reading, "focus_cleanup")
            stopped_at = device.snapshot()
            _require(_text(status) == "Test stopped. Start again to read the slot."
                     and stop.instate(("disabled",)), "stopped_status")
            _focus(root, deadline, selector)
            quiet_until = monotonic() + 0.25
            _wait(root, deadline, lambda: monotonic() >= quiet_until, "reentry_wait")
            _require(device.snapshot() == stopped_at and _text(display) == empty_reading,
                     "focus_restarted")
            cancel.invoke()
            _wait(root, deadline, lambda: not dialog.winfo_exists(), "cancel_close")
            reopened = open_settings()
            _require(draft(reopened)[1] == original_draft, "cancel_changed_draft")
            _one(_widgets(reopened),
                 lambda widget: widget.winfo_class() == "TButton"
                 and _text(widget) == training_text("Cancel"), "cancel_reopened").invoke()
            _wait(root, deadline, lambda: not reopened.winfo_exists(), "cancel_reopened_close")
            _require(device.snapshot() == stopped_at, "cancel_opened_device")
            _require(controller.policy is policy and not published and (
                policy.recorded_samples(), policy.trained_samples(), policy.teach_quality,
            ) == original_policy, "learning_changed")
    finally:
        root.destroy()
    _require(not callback_errors, "tk_callback")
