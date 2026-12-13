"""ShadowPlayer • Signal Catch. Run this file on Windows with Tk and Pillow.

OpenAI-Codex_vision; embedded-page integration OpenAI-Codex. Only the game's own canvas is observed and controlled.
"""

from __future__ import annotations

import json
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass
from math import isfinite
from queue import Empty, Full, Queue
from threading import Lock, Thread

WIDTH, HEIGHT = 480, 300
PAD_Y, HALF, RADIUS = 268, 32, 9
PAD, SIGNAL = "#87f4ef", "#ffb756"
COURSE = (80, 391, 185, 359, 41, 274, 441, 100, 354, 65)
MAX_FRAME_GAP = 0.1
EMBEDDED_MODES = {"Teach", "Imitation"}


class EmbeddedPlayController:
    """Expose a bounded Teach or Imitate view to the main app shell."""

    def __init__(self, widget, mode, policy, start, stop, replace_policy,
                 refresh_policy_state=None):
        if mode not in EMBEDDED_MODES:
            raise ValueError("Embedded Signal Catch pages support Teach or Imitation")
        self.widget = widget
        self.mode = mode
        self.policy = policy
        self._start = start
        self._stop = stop
        self._replace_policy = replace_policy
        self._refresh_policy_state = refresh_policy_state

    def start(self):
        return self._start(self.mode)

    def stop(self, reason="Stopped"):
        return self._stop(reason)

    def set_policy(self, policy):
        if policy is not self.policy and callable(getattr(policy, "reset", None)):
            policy.reset()
        self.policy = policy
        result = self._replace_policy(policy)
        self.refresh_policy_state()
        return result

    def refresh_policy_state(self):
        """Refresh availability controls after an in-place policy update."""
        if callable(self._refresh_policy_state):
            return self._refresh_policy_state()
        return None


class _TeachDemonstrationHandoff:
    """Publish recorded rows once when a Teach round completes or is interrupted."""

    def __init__(self):
        self._published = False

    def begin_round(self):
        self._published = False

    def publish(self, game, policy, callback, source_category, *, completed):
        if (game is None or game.mode != "Teach" or self._published
                or not callable(callback)):
            return False
        rows = tuple(policy.recorded_samples())
        if not rows:
            return False
        self._published = True
        callback(policy, rows, source_category, completed=bool(completed))
        return True


def _cleanup_then_notify(cleanup, notify):
    """Finish stop cleanup before notifying the host; notification errors are contained."""
    cleanup()
    if not callable(notify):
        return True
    try:
        notify()
    except Exception:
        return False
    return True


def _marker_centers(frame):
    """Return marker centers from one canvas image without retaining its pixels."""
    from PIL import Image, ImageChops

    if frame.size != (WIDTH, HEIGHT):
        raise ValueError("Unexpected canvas size")
    rgb = frame.convert("RGB")

    def center(color, min_width, max_width, min_height, max_height,
               min_coverage, max_coverage):
        target = tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
        matches = []
        for channel, value in zip(rgb.split(), target):
            difference = ImageChops.difference(
                channel, Image.new("L", rgb.size, value))
            matches.append(difference.point(
                [255 if sample == 0 else 0 for sample in range(256)]))
        mask = ImageChops.darker(ImageChops.darker(matches[0], matches[1]), matches[2])
        box = mask.getbbox()
        if not box:
            raise ValueError("Missing or malformed marker")

        left, top, right, bottom = box
        width, height = right - left, bottom - top
        if (not min_width <= width <= max_width
                or not min_height <= height <= max_height):
            raise ValueError("Malformed marker")

        region = mask.crop(box).load()
        pixels = {
            (x, y)
            for y in range(height)
            for x in range(width)
            if region[x, y]
        }
        pending = [pixels.pop()]
        component_size = 1
        while pending:
            x, y = pending.pop()
            for neighbor_y in range(max(0, y - 1), min(height, y + 2)):
                for neighbor_x in range(max(0, x - 1), min(width, x + 2)):
                    neighbor = (neighbor_x, neighbor_y)
                    if neighbor in pixels:
                        pixels.remove(neighbor)
                        pending.append(neighbor)
                        component_size += 1
        if pixels:
            raise ValueError("Ambiguous or disconnected marker")

        coverage = component_size / (width * height)
        if not min_coverage <= coverage <= max_coverage:
            raise ValueError("Malformed marker")
        box = (left, top, right, bottom)
        return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2

    signal_x, signal_y = center(SIGNAL, 14, 22, 14, 22, 0.5, 0.9)
    paddle_x, paddle_y = center(PAD, 60, 68, 8, 14, 0.75, 1.0)
    return signal_x, signal_y, paddle_x, paddle_y


def observe(frame):
    """Return the visible signal-to-paddle offset from one canvas image."""
    signal_x, signal_y, paddle_x, paddle_y = _marker_centers(frame)
    return signal_x - paddle_x, max(0, paddle_y - signal_y)


def choose_action(distance):
    return 1 if distance > 9 else -1 if distance < -9 else 0


class UnsupportedImitationAction(RuntimeError):
    """Raised when a model has no evidence-backed action for the observed state."""


def resolve_imitation_action(policy, dx, dy, timestamp=None):
    """Require supported evidence and preserve explicit neutral or continuous actions."""
    temporal_observe = getattr(policy, "observe", None)
    predict = getattr(policy, "predict", None)
    if callable(temporal_observe) and not callable(predict):
        if timestamp is None:
            raise UnsupportedImitationAction(
                "Imitate stopped: this temporal policy requires sequential observations."
            )
        action = temporal_observe(timestamp, dx, dy)
    else:
        supported_predict = getattr(policy, "predict_supported", None)
        action = (supported_predict(dx, dy) if callable(supported_predict)
                  else predict(dx, dy) if callable(predict) else None)
    if action is None:
        raise UnsupportedImitationAction(
            "Imitate stopped: the selected model has no supported action for this observation. "
            "Unknown is not treated as neutral; add relevant examples or choose Manual mode."
        )
    if (type(action) not in (int, float) or not isfinite(action)
            or not -1 <= action <= 1):
        raise UnsupportedImitationAction("Imitate stopped: the model returned an invalid action.")
    return action


def input_source_category(sources):
    """Classify selected Teach input without retaining a device identity."""
    try:
        selected = frozenset(sources)
    except TypeError as error:
        raise ValueError("Input sources must be iterable") from error
    keyboard = {"Keyboard"}
    pointer = {"Mouse / touchpad pointer", "Touchscreen", "Stylus / pen"}
    controller = {
        "Game controller", "Steering wheel", "Accelerator pedal", "Brake pedal",
        "Clutch pedal", "Gear shifter", "Flight stick", "Throttle lever",
        "Rudder pedals", "Arcade stick",
    }
    if any(type(source) is not str for source in selected):
        raise ValueError("Input source labels must be text")
    families = set()
    if selected & keyboard:
        families.add("manual_keyboard")
    if selected & pointer:
        families.add("manual_pointer")
    if selected & controller:
        families.add("manual_game_controller")
    if selected - keyboard - pointer - controller:
        return "unknown"
    if not families:
        return "unknown"
    return next(iter(families)) if len(families) == 1 else "mixed"


def requires_strategy_aware_import(candidate):
    """Keep v5 strategy and row provenance intact in the strategy-aware main app."""
    return (
        type(getattr(candidate, "package_version", None)) is int
        and candidate.package_version >= 5
        and hasattr(candidate, "model")
        and hasattr(candidate, "temporal_model")
        and hasattr(candidate, "sample_sources")
    )


def imitation_policy_description(policy):
    """Describe the selected local policy without implying an automatic fallback."""
    name = getattr(policy, "strategy_name", None)
    if type(name) is not str or not name:
        name = "PlayStyle nearest-neighbor"
    if not getattr(policy, "ready", False):
        return f"{name} is unavailable or untrained; no other strategy is selected automatically."
    return f"{name} predicts only on this in-app canvas; no external window receives input."


@dataclass(frozen=True)
class SignalObservation:
    """One pixel-derived state and its bounded temporal motion estimate."""

    captured_at: float
    dx: float
    dy: float
    signal_x: float
    signal_y: float
    paddle_x: float
    signal_velocity_x: float
    signal_velocity_y: float
    paddle_velocity_x: float
    relative_velocity_x: float
    event: str


class SignalCatchSession:
    """Keep only a short in-memory history for an explicitly started canvas run."""

    HISTORY_CAPACITY = 8
    CONTACT_GAP = RADIUS + 5.5
    CONTACT_WINDOW = 40.0
    RESET_RISE = 80.0
    CONTROL_LOOKAHEAD = 0.05

    def __init__(self):
        self._history = deque(maxlen=self.HISTORY_CAPACITY)
        self._active = False

    @property
    def active(self):
        return self._active

    @property
    def memory_size(self):
        return len(self._history)

    @property
    def latest(self):
        return self._history[-1] if self._history else None

    def activate(self):
        self.clear()
        self._active = True

    def clear(self):
        self._history.clear()
        self._active = False

    def observe(self, frame, captured_at):
        if not self._active:
            raise RuntimeError("Start a Signal Catch mode before observing its canvas")
        if type(captured_at) not in (int, float) or not isfinite(captured_at):
            self.clear()
            raise ValueError("Invalid canvas observation timestamp")

        previous = self.latest
        if previous is not None:
            elapsed = captured_at - previous.captured_at
            if elapsed <= 0 or elapsed > MAX_FRAME_GAP:
                self.clear()
                raise ValueError("Canvas observation expired; start a new round")

        try:
            signal_x, signal_y, paddle_x, paddle_y = _marker_centers(frame)
        except Exception:
            self.clear()
            raise

        dx = signal_x - paddle_x
        dy = max(0, paddle_y - signal_y)
        signal_velocity_x = 0.0
        signal_velocity_y = 0.0
        paddle_velocity_x = 0.0
        relative_velocity_x = 0.0
        event = "tracking-started"

        if previous is not None:
            elapsed = captured_at - previous.captured_at
            reset = dy > previous.dy + self.RESET_RISE
            if not reset:
                signal_velocity_x = (signal_x - previous.signal_x) / elapsed
                signal_velocity_y = (signal_y - previous.signal_y) / elapsed
            paddle_velocity_x = (paddle_x - previous.paddle_x) / elapsed
            relative_velocity_x = signal_velocity_x - paddle_velocity_x

            if reset:
                if previous.dy <= self.CONTACT_WINDOW:
                    event = (
                        "catch-estimated"
                        if abs(previous.dx) <= HALF + 10
                        else "miss-estimated"
                    )
                else:
                    event = "signal-reset"
            elif signal_y > previous.signal_y:
                event = "signal-falling"
            elif abs(paddle_velocity_x) > 1:
                event = "paddle-moving"
            else:
                event = "tracking"

        observation = SignalObservation(
            captured_at=captured_at,
            dx=dx,
            dy=dy,
            signal_x=signal_x,
            signal_y=signal_y,
            paddle_x=paddle_x,
            signal_velocity_x=signal_velocity_x,
            signal_velocity_y=signal_velocity_y,
            paddle_velocity_x=paddle_velocity_x,
            relative_velocity_x=relative_velocity_x,
            event=event,
        )
        self._history.append(observation)
        return observation

    def control_error(self, observation):
        if not self._active or self.latest is not observation:
            raise RuntimeError("A current active canvas observation is required")
        if self.memory_size < 2:
            return observation.dx

        seconds_to_contact = max(
            0.0,
            (observation.dy - self.CONTACT_GAP)
            / max(1.0, observation.signal_velocity_y),
        )
        lookahead = min(seconds_to_contact, self.CONTROL_LOOKAHEAD)
        return observation.dx + observation.relative_velocity_x * lookahead


class CanvasCaptureWorker:
    """Capture only a requested canvas handle without blocking the Tk event loop."""

    def __init__(self, capture=None):
        self._capture = capture or self._capture_window
        self._requests = Queue(maxsize=1)
        self._results = Queue(maxsize=1)
        self._lock = Lock()
        self._thread = None
        self._generation = 0
        self._busy = False

    @staticmethod
    def _capture_window(window_handle):
        from PIL import ImageGrab

        return ImageGrab.grab(window=window_handle)

    @staticmethod
    def _close_frame(frame):
        close = getattr(frame, "close", None)
        if callable(close):
            close()

    def request(self, window_handle):
        with self._lock:
            if self._busy:
                return False
            self._busy = True
            generation = self._generation
            if self._thread is None:
                self._thread = Thread(target=self._run, daemon=True)
                try:
                    self._thread.start()
                except Exception:
                    self._busy = False
                    self._thread = None
                    raise
            try:
                self._requests.put_nowait((generation, window_handle))
            except Full:
                self._busy = False
                return False
            return True

    @property
    def generation(self):
        with self._lock:
            return self._generation

    @property
    def busy(self):
        with self._lock:
            return self._busy

    def poll(self):
        try:
            return self._results.get_nowait()
        except Empty:
            return None

    def invalidate(self):
        with self._lock:
            self._generation += 1
            while True:
                try:
                    result = self._results.get_nowait()
                except Empty:
                    break
                self._close_frame(result[1])

    def _run(self):
        while True:
            generation, window_handle = self._requests.get()
            with self._lock:
                current = generation == self._generation
                if not current:
                    self._busy = False
            if not current:
                continue

            frame = None
            error = None
            try:
                frame = self._capture(window_handle)
            except Exception as caught:
                error = f"{type(caught).__name__}: {caught}"
            captured_at = time.monotonic()

            discard = False
            with self._lock:
                self._busy = False
                if generation != self._generation:
                    discard = True
                else:
                    try:
                        self._results.put_nowait(
                            (generation, frame, captured_at, error)
                        )
                    except Full:
                        discard = True
            if discard:
                self._close_frame(frame)


@dataclass
class Round:
    mode: str
    x: float = WIDTH / 2
    y: float = 18
    drops: int = 0
    catches: int = 0
    seconds: float = 0
    travel_px: float = 0
    reversals: int = 0
    last_direction: int = 0

    def advance(self, action, dt):
        if (self.drops == len(COURSE) or type(action) not in (int, float)
                or not isfinite(action) or not -1 <= action <= 1 or not 0 < dt <= 0.1):
            raise ValueError("Invalid step")
        self.seconds += dt
        old = self.x
        self.x = min(WIDTH - HALF, max(HALF, old + action * 360 * dt))
        self.travel_px += abs(self.x - old)
        if self.x != old:
            direction = 1 if action > 0 else -1
            self.reversals += int(self.last_direction == -direction)
            self.last_direction = direction
        self.y += (156 + self.drops * 9) * dt
        if self.y + RADIUS >= PAD_Y:
            self.catches += int(abs(COURSE[self.drops] - self.x) <= HALF)
            self.drops += 1
            self.y = 18


def main(parent=None, policy=None, *, embedded_mode=None, policy_changed=None,
         quality_changed=None, demonstration_changed=None):
    import tkinter as tk
    from tkinter import messagebox, ttk
    if __package__:
        from .play_style import PlayStyle
        from .human_input import HumanInputTimeline, format_quality_summary
        from .input_devices import (
            AxisCalibration, InputDeviceSession, JOYSTICK_AXES, JOYSTICK_SOURCES,
            JoystickBinding, SOURCE_KEYBOARD, SOURCE_SHARED_POINTER,
            SOURCE_STYLUS, SOURCE_TOUCHSCREEN, SUPPORTED_SOURCES,
            TimedControlHistory, Win32CanvasPointerBridge, combine_controls,
        )
    else:
        from play_style import PlayStyle
        from human_input import HumanInputTimeline, format_quality_summary
        from input_devices import (
            AxisCalibration, InputDeviceSession, JOYSTICK_AXES, JOYSTICK_SOURCES,
            JoystickBinding, SOURCE_KEYBOARD, SOURCE_SHARED_POINTER,
            SOURCE_STYLUS, SOURCE_TOUCHSCREEN, SUPPORTED_SOURCES,
            TimedControlHistory, Win32CanvasPointerBridge, combine_controls,
        )

    if parent is None and embedded_mode is not None:
        raise ValueError("An embedded mode requires its parent frame")
    if parent is not None and embedded_mode not in EMBEDDED_MODES:
        raise ValueError("An embedded Teach or Imitation page requires its parent frame")
    policy = policy if policy is not None else PlayStyle()
    standalone = parent is None
    root = tk.Tk() if standalone else parent.winfo_toplevel()
    if standalone:
        root.title("ShadowPlayer  /  Signal Catch")
        root.resizable(False, False)
        root.configure(bg="#101c28")
        surface = root
    else:
        surface = tk.Frame(parent, bg="#101c28", padx=20, pady=18)
        surface.pack(fill="both", expand=True)
    mode_title = ("Signal Catch" if standalone else
                  "Teach · Signal Catch" if embedded_mode == "Teach" else "Imitate · Signal Catch")
    mode_heading = tk.StringVar(value=mode_title)
    tk.Label(surface, textvariable=mode_heading, fg="white", bg="#101c28",
             font=("Segoe UI", 16, "bold"), pady=8).pack(anchor="w")
    status = tk.StringVar(value="Catch the gold signals  •  Choose a mode")
    if embedded_mode == "Teach":
        status.set("Synthetic in-app practice. Starting a new Teach round replaces the current in-memory demonstration.")
    elif embedded_mode == "Imitation":
        status.set(imitation_policy_description(policy))
    tk.Label(surface, textvariable=status, fg="white", bg="#101c28",
             font=("Segoe UI", 11, "bold"), pady=8, wraplength=950, justify="left").pack(anchor="w")
    canvas = tk.Canvas(surface, width=WIDTH, height=HEIGHT, bg="#08121e",
                       highlightthickness=0, bd=0)
    canvas.pack(anchor="w", pady=(4, 0))
    for x in range(0, WIDTH, 40):
        canvas.create_line(x, 0, x, HEIGHT, fill="#132638")
    for y in range(0, HEIGHT, 40):
        canvas.create_line(0, y, WIDTH, y, fill="#132638")
    canvas.create_line(0, PAD_Y, WIDTH, PAD_Y, fill="#376071", dash=(4, 6))
    pad = canvas.create_rectangle(208, PAD_Y, 272, PAD_Y + 11, fill=PAD, outline="")
    orb = canvas.create_oval(71, 9, 89, 27, fill=SIGNAL, outline="")
    controls = tk.Frame(surface, bg="#101c28")
    controls.pack(pady=8)
    game = None
    teach_handoff = _TeachDemonstrationHandoff()
    pending = None
    previous = 0.0
    session = None
    input_timeline = HumanInputTimeline()
    input_session = InputDeviceSession()
    capture_worker = CanvasCaptureWorker()
    capture_requested_at = None
    keys = set()
    scores = {}
    results = tk.StringVar()
    quality_status = tk.StringVar(value=format_quality_summary(getattr(policy, "teach_quality", None)))
    controller = None
    embedded_start_button = None
    input_status = tk.StringVar(
        value="Keyboard arrows are available. Additional device inputs are off."
    )
    recorded_direction_states = set()
    latest_device_control = None
    last_device_poll_at = 0.0
    timed_controls = TimedControlHistory()

    def canvas_has_focus():
        try:
            return root.focus_get() is canvas
        except tk.TclError:
            return False

    if embedded_mode == "Teach":
        input_session.pointer_bridge = Win32CanvasPointerBridge(
            input_session.receive_pointer, canvas_has_focus,
            lambda: input_session.enabled_sources,
        )

    def current_teach_control():
        keyboard = (int("Right" in keys) - int("Left" in keys)
                    if input_session.keyboard_enabled else 0)
        if latest_device_control is None:
            return keyboard
        return combine_controls((keyboard, latest_device_control))

    def sync_teach_input(control, timestamp):
        nonlocal recorded_direction_states
        desired = set()
        if control < -0.01:
            desired.add("Left")
        elif control > 0.01:
            desired.add("Right")
        for key in sorted(recorded_direction_states - desired):
            input_timeline.record_key(key, False, timestamp)
        for key in sorted(desired - recorded_direction_states):
            input_timeline.record_key(key, True, timestamp)
        recorded_direction_states = desired
        timed_controls.record(timestamp, control)

    def open_input_settings():
        if embedded_mode != "Teach":
            return
        stop("Teach paused while input settings are open.")
        dialog = tk.Toplevel(root)
        dialog.title("Teach input devices · this session only")
        dialog.geometry("1280x730")
        dialog.minsize(960, 620)
        dialog.transient(root)
        dialog.grab_set()
        content = ttk.Frame(dialog, padding=14)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Explicitly selected inputs are read only while Teach is running and its Signal Catch canvas has focus.",
                  wraplength=1100, justify="left").pack(anchor="w", pady=(0, 8))
        ttk.Label(content, text="Settings stay in memory for this app session. Device names and identifiers are not stored.",
                  wraplength=1100, justify="left").pack(anchor="w", pady=(0, 10))

        source_frame = ttk.LabelFrame(content, text="Input sources", padding=8)
        source_frame.pack(fill="x", pady=(0, 10))
        source_vars = {}
        for index, source in enumerate(SUPPORTED_SOURCES):
            variable = tk.BooleanVar(master=dialog, value=source in input_session.enabled_sources)
            source_vars[source] = variable
            ttk.Checkbutton(source_frame, text=source, variable=variable).grid(
                row=index // 4, column=index % 4, sticky="w", padx=6, pady=2,
            )
        ttk.Label(source_frame, text="Touchpad cursor movement may be indistinguishable from a mouse. Windows 11 PT_TOUCHPAD support is used only if available.",
                  wraplength=1080, justify="left").grid(
            row=(len(SUPPORTED_SOURCES) + 3) // 4, column=0, columnspan=4,
            sticky="w", padx=6, pady=(7, 0),
        )

        mapping_frame = ttk.LabelFrame(content, text="WinMM slot and control mapping", padding=8)
        mapping_frame.pack(fill="both", expand=True)
        ttk.Label(mapping_frame, text="Each row maps one selected joystick slot to horizontal practice control. Calibrate min/center/max, dead zone, inversion, buttons and POV. For accelerator, brake, clutch or other one-way pedals, select Unipolar and choose whether rest is at min or max.",
                  wraplength=1080, justify="left").pack(anchor="w", pady=(0, 8))
        table = ttk.Frame(mapping_frame)
        table.pack(fill="both", expand=True)
        headings = ("Source", "Slot", "Axis", "Min", "Center", "Max", "Dead zone", "Invert", "Left button", "Right button", "Unipolar", "Zero at max", "POV")
        widths = (20, 6, 7, 8, 8, 8, 9, 7, 11, 12, 8, 11, 6)
        for column, (heading, width) in enumerate(zip(headings, widths)):
            ttk.Label(table, text=heading, width=width, anchor="w").grid(
                row=0, column=column, sticky="w", padx=2, pady=(0, 4),
            )
        binding_vars = {}

        def entry(parent, variable, width=7):
            return ttk.Entry(parent, textvariable=variable, width=width)

        for row, source in enumerate(JOYSTICK_SOURCES, 1):
            binding = input_session.bindings[source]
            values = {
                "slot": tk.StringVar(master=dialog, value=str(binding.slot)),
                "axis": tk.StringVar(master=dialog, value=binding.axis or "None"),
                "minimum": tk.StringVar(master=dialog, value=str(binding.calibration.minimum)),
                "center": tk.StringVar(master=dialog, value=str(binding.calibration.center)),
                "maximum": tk.StringVar(master=dialog, value=str(binding.calibration.maximum)),
                "deadzone": tk.StringVar(master=dialog, value=f"{binding.calibration.deadzone:.2f}"),
                "inverted": tk.BooleanVar(master=dialog, value=binding.calibration.inverted),
                "unipolar": tk.BooleanVar(master=dialog, value=binding.calibration.unipolar),
                "zero_at_max": tk.BooleanVar(master=dialog, value=binding.calibration.zero_at_max),
                "left": tk.StringVar(master=dialog, value="off" if binding.left_button is None else str(binding.left_button)),
                "right": tk.StringVar(master=dialog, value="off" if binding.right_button is None else str(binding.right_button)),
                "pov": tk.BooleanVar(master=dialog, value=binding.use_pov),
            }
            binding_vars[source] = values
            ttk.Label(table, text=source, width=widths[0]).grid(row=row, column=0, sticky="w", padx=2, pady=2)
            ttk.Spinbox(table, from_=0, to=15, textvariable=values["slot"], width=widths[1]).grid(row=row, column=1, padx=2)
            ttk.Combobox(table, values=("None", *JOYSTICK_AXES), state="readonly",
                         textvariable=values["axis"], width=widths[2] - 1).grid(row=row, column=2, padx=2)
            for column, name in enumerate(("minimum", "center", "maximum"), 3):
                entry(table, values[name], widths[column] - 1).grid(row=row, column=column, padx=2)
            entry(table, values["deadzone"], widths[6] - 1).grid(row=row, column=6, padx=2)
            ttk.Checkbutton(table, variable=values["inverted"]).grid(row=row, column=7, padx=2)
            entry(table, values["left"], widths[8] - 1).grid(row=row, column=8, padx=2)
            entry(table, values["right"], widths[9] - 1).grid(row=row, column=9, padx=2)
            ttk.Checkbutton(table, variable=values["unipolar"]).grid(row=row, column=10, padx=2)
            ttk.Checkbutton(table, variable=values["zero_at_max"]).grid(row=row, column=11, padx=2)
            ttk.Checkbutton(table, variable=values["pov"]).grid(row=row, column=12, padx=2)

        footer = ttk.Frame(content)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=input_status, wraplength=850, justify="left").pack(side="left", fill="x", expand=True)

        def parse_button(value):
            value = value.get().strip().lower()
            if value in ("", "off", "none"):
                return None
            result = int(value)
            if not 0 <= result < 32:
                raise ValueError("Button mappings must be off or 0–31")
            return result

        def apply_settings():
            try:
                selected = {source for source, variable in source_vars.items() if variable.get()}
                if not selected:
                    raise ValueError("Select at least one input source before applying Teach settings")
                bindings = {}
                for source, values in binding_vars.items():
                    calibration = AxisCalibration(
                        int(values["minimum"].get()), int(values["center"].get()),
                        int(values["maximum"].get()), float(values["deadzone"].get()),
                        bool(values["inverted"].get()), bool(values["unipolar"].get()),
                        bool(values["zero_at_max"].get()),
                    )
                    axis = values["axis"].get()
                    if axis == "None":
                        axis = None
                    bindings[source] = JoystickBinding(
                        source=source, slot=int(values["slot"].get()), axis=axis,
                        calibration=calibration,
                        left_button=parse_button(values["left"]),
                        right_button=parse_button(values["right"]),
                        use_pov=bool(values["pov"].get()),
                    )
                input_session.configure(selected, bindings)
                input_status.set(
                    "Saved in memory only. Start Teach to enable selected sources; reads stop when its canvas loses focus."
                    if selected - {SOURCE_KEYBOARD} else
                    "Keyboard only. Additional device inputs are off."
                )
                dialog.destroy()
            except (ValueError, TypeError, tk.TclError) as error:
                messagebox.showerror("Invalid input mapping", str(error), parent=dialog)

        ttk.Button(footer, text="Apply", command=apply_settings).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text="Cancel", command=dialog.destroy).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

    def publish_quality(summary):
        policy.teach_quality = summary
        quality_status.set(format_quality_summary(summary))
        if quality_changed is not None:
            quality_changed(summary)

    def stop(reason, *, teach_round_completed=False):
        nonlocal game, pending, session, capture_requested_at, latest_device_control, last_device_poll_at
        stopped_game = game
        teach_game = stopped_game if getattr(stopped_game, "mode", None) == "Teach" else None
        teach_policy = policy
        try:
            teach_source = input_source_category(input_session.enabled_sources)
        except Exception:
            teach_source = "unknown"

        def finish_stop():
            nonlocal game, pending, session, capture_requested_at
            nonlocal latest_device_control, last_device_poll_at
            if pending is not None:
                try:
                    root.after_cancel(pending)
                except tk.TclError:
                    pass
                pending = None
            try:
                capture_worker.invalidate()
            except Exception as error:
                print(f"Signal Catch capture cleanup failed: {error}", file=sys.stderr)
            capture_requested_at = None
            keys.clear()
            recorded_direction_states.clear()
            latest_device_control = None
            last_device_poll_at = 0.0
            try:
                input_session.stop()
            except Exception as error:
                print(f"Signal Catch input release failed: {error}", file=sys.stderr)
            if session is not None:
                try:
                    session.clear()
                except Exception as error:
                    print(f"Signal Catch observation cleanup failed: {error}", file=sys.stderr)
                session = None
            try:
                input_timeline.clear()
                timed_controls.clear()
                reset_policy = getattr(policy, "reset", None)
                if callable(reset_policy):
                    reset_policy()
            except Exception as error:
                print(f"Signal Catch transient state cleanup failed: {error}", file=sys.stderr)
            if embedded_mode == "Teach":
                try:
                    input_status.set("Inputs released. Selected sources are idle until a focused Teach round starts.")
                except tk.TclError:
                    pass
            if game is not None:
                try:
                    status.set(reason)
                except tk.TclError:
                    pass
            game = None

        notification_ok = _cleanup_then_notify(
            finish_stop,
            lambda: teach_handoff.publish(
                teach_game, teach_policy, demonstration_changed, teach_source,
                completed=bool(teach_round_completed),
            ),
        )
        if not notification_ok:
            try:
                status.set(
                    f"{reason} Recorded Teach rows remain in memory, but the review list could not refresh. "
                    "The notification did not change the in-memory policy."
                )
            except tk.TclError:
                pass

    def draw():
        x, y = COURSE[game.drops], game.y
        canvas.coords(orb, x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS)
        canvas.coords(pad, game.x - HALF, PAD_Y, game.x + HALF, PAD_Y + 11)
        if session is not None and session.latest is not None:
            observation = session.latest
            activity = (
                f"Event {observation.event}    /    "
                f"Memory {session.memory_size}/{session.HISTORY_CAPACITY}"
            )
        else:
            activity = "Canvas observation inactive"
        status.set(
            f"{game.mode}    /    Drop {game.drops + 1} of {len(COURSE)}    /    "
            f"Caught {game.catches}    /    {activity}"
        )

    def tick():
        nonlocal pending, previous, capture_requested_at, latest_device_control, last_device_poll_at
        pending = None
        if game is None or root.focus_get() is not canvas:
            stop("Paused on focus loss. Start a new round.")
            return
        action = int("Right" in keys) - int("Left" in keys)
        teach_control = None
        if embedded_mode == "Teach" and game.mode == "Teach":
            if not input_session.enabled_sources:
                stop("Teach stopped because no input source is selected; no neutral action was recorded.")
                return
            try:
                poll_at = time.monotonic()
                if not input_session.active or poll_at - last_device_poll_at >= 0.02:
                    latest_device_control = input_session.poll(
                        focused=True, canvas_handle=canvas.winfo_id(),
                        paddle_x=game.x, canvas_width=WIDTH,
                    )
                    last_device_poll_at = poll_at
                if input_session.selected_sources_are_unavailable:
                    stop("Teach stopped because every selected input source is unavailable; no neutral action was recorded.")
                    return
                teach_control = current_teach_control()
                sync_teach_input(teach_control, time.monotonic())
                if latest_device_control is not None and input_session.status:
                    input_status.set("Input status · " + " · ".join(
                        f"{name}: {value}" for name, value in sorted(input_session.status.items())
                    ))
            except Exception as error:
                stop("Teach stopped after invalid input-device data.")
                print(f"Signal Catch device input stopped: {error}", file=sys.stderr)
                return
        if game.mode != "Human":
            try:
                if session is None or not session.active:
                    raise RuntimeError("Canvas observation is not active")
                if sys.platform != "win32":
                    raise RuntimeError("Visual mode requires Windows")
                result = capture_worker.poll()
                now = time.monotonic()
                if capture_requested_at is None:
                    capture_requested_at = now
                    if not capture_worker.request(canvas.winfo_id()):
                        raise RuntimeError("Previous canvas capture has not returned")
                    pending = root.after(5, tick)
                    return
                if result is None:
                    if now - capture_requested_at > MAX_FRAME_GAP:
                        raise TimeoutError("Canvas capture exceeded 100 ms")
                    pending = root.after(5, tick)
                    return

                generation, frame, captured_at, capture_error = result
                requested_at = capture_requested_at
                capture_requested_at = None
                try:
                    if generation != capture_worker.generation:
                        raise RuntimeError("Stale canvas capture response")
                    if capture_error:
                        raise RuntimeError(capture_error)
                    if frame is None or captured_at - requested_at > MAX_FRAME_GAP:
                        raise TimeoutError("Canvas frame expired before analysis")
                    if time.monotonic() - captured_at > MAX_FRAME_GAP:
                        raise TimeoutError("Canvas frame expired before analysis")
                    observation = session.observe(frame, captured_at)
                finally:
                    capture_worker._close_frame(frame)

                if game.mode == "Visual":
                    action = choose_action(session.control_error(observation))
                elif game.mode == "Imitation":
                    action = resolve_imitation_action(
                        policy, observation.dx, observation.dy, observation.captured_at,
                    )
                else:
                    continuous_control = (
                        timed_controls.at(observation.captured_at)
                        if embedded_mode == "Teach"
                        and bool(input_session.enabled_sources - {SOURCE_KEYBOARD})
                        else None
                    )
                    aligned = input_timeline.sample(
                        observation.captured_at, observation.dx, observation.dy,
                        control=continuous_control,
                    )
                    action = aligned.control if aligned.control is not None else aligned.action
                    policy.record(
                        observation.captured_at,
                        observation.dx,
                        observation.dy,
                        action,
                    )
                    publish_quality(input_timeline.quality_summary)
            except UnsupportedImitationAction as error:
                stop(str(error))
                return
            except Exception as error:
                stop("Observation stopped. Start a new round.")
                print(f"Visual session stopped: {error}", file=sys.stderr)
                return
        now = time.monotonic()
        elapsed = now - previous
        if not 0 < elapsed <= MAX_FRAME_GAP:
            stop("Frame expired or delayed over 100 ms. Start a new round.")
            return
        try:
            game.advance(action, elapsed)
        except Exception as error:
            stop("Round stopped after an invalid update.")
            print(f"Signal Catch stopped: {error}", file=sys.stderr)
            return
        previous = now
        if game.drops == len(COURSE):
            scores[game.mode] = (f"{game.catches}/{game.drops}  •  {game.travel_px:.0f} px"
                                 f"  •  {game.reversals} turns  •  {game.seconds:.1f} s")
            if game.mode == "Teach":
                try:
                    policy.train()
                except Exception as error:
                    print(f"Signal Catch Teach training failed: {error}", file=sys.stderr)
                if policy_changed is not None:
                    try:
                        policy_changed(policy, "teach_trained")
                    except Exception as error:
                        print(f"Signal Catch Teach state update failed: {error}", file=sys.stderr)
            try:
                results.set("\n".join(f"{m}    {scores.get(m, 'No completed round')}" for m in ("Human", "Teach", "Visual", "Imitation")))
                print(json.dumps(asdict(game)), flush=True)
            except Exception as error:
                print(f"Signal Catch result display failed: {error}", file=sys.stderr)
            stop("Round complete. Replay the same course in either mode.",
                 teach_round_completed=game.mode == "Teach")
            return
        draw()
        pending = root.after(25, tick)

    def start(mode):
        nonlocal game, previous, pending, session, latest_device_control, last_device_poll_at
        if mode == "Teach" and not input_session.enabled_sources:
            status.set("Select at least one input source before starting Teach. No samples were changed.")
            return
        stop("Stopped")
        # Import capture dependencies before starting the frame deadline.
        if mode != "Human":
            try:
                from PIL import ImageChops, ImageGrab
            except ImportError:
                status.set("Visual modes require Pillow with window capture.")
                return
        if mode == "Imitation" and not policy.ready:
            status.set("Complete a Teach round with varied moves first.")
            return
        if mode == "Teach":
            if policy.sample_count and not messagebox.askokcancel(
                "Replace Signal Catch demonstration",
                f"Starting a new Teach round clears the current {policy.sample_count} in-memory samples and model. "
                "Export the learning ZIP first if you want to keep them.",
                parent=root,
            ):
                status.set("Teach round cancelled. The current demonstration and model were kept.")
                return
            policy.clear()
            if policy_changed is not None:
                policy_changed(policy, "teach_reset")
        canvas.focus_set()
        game = Round(mode)
        if mode == "Teach":
            teach_handoff.begin_round()
        if mode != "Human":
            session = SignalCatchSession()
            session.activate()
        if mode == "Teach":
            latest_device_control = None
            last_device_poll_at = 0.0
            recorded_direction_states.clear()
            timed_controls.clear()
            timed_controls.record(time.monotonic(), 0.0)
            input_timeline.activate()
            publish_quality(input_timeline.quality_summary)
        draw()
        previous = time.monotonic()
        pending = root.after(35, tick)

    def close():
        stop("Window closed")
        if standalone:
            root.destroy()

    def transfer(export):
        nonlocal policy
        from tkinter import filedialog, messagebox
        from pathlib import Path
        from zipfile import BadZipFile

        if __package__:
            from .learning_package import (
                load_package, prepare_package_preview, save_package_preview,
            )
            from .scope_preview import format_package_preview
        else:
            from learning_package import (
                load_package, prepare_package_preview, save_package_preview,
            )
            from scope_preview import format_package_preview
        stop("Stopped for data transfer")
        options = dict(parent=root, filetypes=[("Signal Catch ZIP", "*.zip")])
        try:
            if export:
                if not policy.ready:
                    status.set("Train or load a demonstration before exporting.")
                    return
                path = filedialog.asksaveasfilename(
                    **options, defaultextension=".zip", confirmoverwrite=False,
                    title="Export to a new ZIP file",
                )
                if path:
                    plan = prepare_package_preview(
                        policy, source_category="unknown",
                        consent_scope="this_local_export_only",
                    )
                    if not messagebox.askokcancel(
                        "Review learning ZIP export",
                        format_package_preview(plan), parent=root,
                    ):
                        status.set("Export cancelled. No file was saved.")
                        return
                    save_package_preview(plan, Path(path))
                    status.set("Demonstration exported.")
            else:
                path = filedialog.askopenfilename(**options)
                if not path:
                    return
                candidate = load_package(Path(path))
                if requires_strategy_aware_import(candidate):
                    messagebox.showinfo(
                        "Use the main Windows app",
                        "This v5 ZIP preserves per-example sources and may include an explicitly selected temporal model. "
                        "The standalone Signal Catch window cannot preserve or choose those strategies. "
                        "Open the ZIP in the main app under Learning data; the current model was kept.",
                        parent=root,
                    )
                    status.set("Version 5 ZIP was not applied here. Open it in the main app under Learning data.")
                    return
                if not messagebox.askokcancel(
                    "Load demonstration",
                    f"Replace the current demonstration with {candidate.sample_count} samples? "
                    "Play will stay stopped.",
                    parent=root,
                ):
                    return
                policy = candidate
                publish_quality(getattr(policy, "teach_quality", None))
                scores.clear()
                results.set("")
                status.set("Loaded. Choose Imitate to start a new round.")
        except FileExistsError:
            status.set("File exists. Choose a new name.")
        except (OSError, ValueError, BadZipFile, RuntimeError, EOFError):
            status.set("Transfer failed. Your current demonstration is unchanged.")

    if standalone:
        for label, command in (("Manual", lambda: start("Human")),
                               ("Teach", lambda: start("Teach")),
                               ("Imitate", lambda: start("Imitation")),
                               ("Visual rule", lambda: start("Visual")),
                               ("Stop (Esc)", lambda: stop("Stopped"))):
            tk.Button(controls, text=label, command=command, padx=8).pack(side="left", padx=4)
        files = tk.Frame(surface, bg="#101c28")
        files.pack(pady=4)
        for label, export in (("Export learning data…", True), ("Load learning data…", False)):
            tk.Button(files, text=label, command=lambda mode=export: transfer(mode)).pack(side="left", padx=4)
        tk.Label(surface, text="← / → move   •   Esc stops   •   Only Manual skips canvas capture\nTeach replaces the in-memory demo. Finish a round, then choose Imitate.",
                 bg="#101c28", fg="#b7cbd8").pack(anchor="w", pady=5)
        tk.Label(surface, textvariable=results, height=4, bg="#101c28", fg=PAD, pady=8).pack(anchor="w")
        tk.Label(surface, textvariable=quality_status, bg="#101c28", fg="#87f4ef",
                 wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))
    else:
        selected_label = "Teach" if embedded_mode == "Teach" else "Imitate"
        embedded_start_button = tk.Button(
            controls, text=f"Start {selected_label}", command=lambda: controller.start(),
            padx=14, pady=6,
        )
        embedded_start_button.pack(side="left", padx=4)
        tk.Button(controls, text="Stop and clear session", command=lambda: controller.stop(),
                  padx=10, pady=6).pack(side="left", padx=4)
        if embedded_mode == "Teach":
            tk.Button(controls, text="Input device settings…", command=open_input_settings,
                      padx=10, pady=6).pack(side="left", padx=4)
        explainer = (
            "Teach records actions delivered to this in-app canvas. Selected local inputs are released on stop or focus loss; the image observer reads this canvas only."
            if embedded_mode == "Teach" else
            imitation_policy_description(policy)
        )
        tk.Label(surface, text=explainer, bg="#101c28", fg="#b7cbd8",
                 wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))
        tk.Label(surface, textvariable=results, height=4, bg="#101c28", fg=PAD, pady=8).pack(anchor="w")
        if embedded_mode == "Teach":
            tk.Label(surface, textvariable=input_status, bg="#101c28", fg="#87f4ef",
                     wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))
            tk.Label(surface, textvariable=quality_status, bg="#101c28", fg="#87f4ef",
                     wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))

    def refresh_embedded_start_button():
        if embedded_start_button is not None:
            enabled = policy.ready or embedded_mode == "Teach"
            embedded_start_button.configure(state="normal" if enabled else "disabled")

    def replace_policy(candidate):
        nonlocal policy
        stop("Loaded learning data; no round is running.")
        policy = candidate
        publish_quality(getattr(policy, "teach_quality", None))
        scores.clear()
        results.set("")
        refresh_embedded_start_button()
        return policy
    def key_down(event):
        if event.keysym not in ("Left", "Right"):
            return
        keys.add(event.keysym)
        if game is not None and game.mode == "Teach":
            try:
                if embedded_mode == "Teach":
                    sync_teach_input(current_teach_control(), time.monotonic())
                else:
                    input_timeline.record_key(event.keysym, True, time.monotonic())
            except ValueError as error:
                stop("Teaching stopped after an invalid input event.")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)

    def key_up(event):
        if event.keysym not in ("Left", "Right"):
            return
        keys.discard(event.keysym)
        if game is not None and game.mode == "Teach":
            try:
                if embedded_mode == "Teach":
                    sync_teach_input(current_teach_control(), time.monotonic())
                else:
                    input_timeline.record_key(event.keysym, False, time.monotonic())
            except ValueError as error:
                stop("Teaching stopped after an invalid input event.")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)

    canvas.bind("<KeyPress>", key_down)
    canvas.bind("<KeyRelease>", key_up)
    if embedded_mode == "Teach":
        canvas.bind("<Motion>", lambda event: input_session.record_shared_pointer(event.x, event.y))
    canvas.bind("<FocusOut>", lambda _: stop("Focus lost. Start a new round."))
    if standalone:
        root.bind("<Escape>", lambda _: stop("Stopped"))
        root.protocol("WM_DELETE_WINDOW", close)
        root.mainloop()
        return None

    surface.bind("<Escape>", lambda _event: (stop("Stopped"), "break")[1])
    controller = EmbeddedPlayController(
        surface, embedded_mode, policy, start, stop, replace_policy,
        refresh_embedded_start_button,
    )
    refresh_embedded_start_button()
    return controller


if __name__ == "__main__":
    main()
