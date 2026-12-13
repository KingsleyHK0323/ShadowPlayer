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

    def __init__(self, widget, mode, policy, start, stop, replace_policy):
        if mode not in EMBEDDED_MODES:
            raise ValueError("Embedded Signal Catch pages support Teach or Imitation")
        self.widget = widget
        self.mode = mode
        self.policy = policy
        self._start = start
        self._stop = stop
        self._replace_policy = replace_policy

    def start(self):
        return self._start(self.mode)

    def stop(self, reason="Stopped"):
        return self._stop(reason)

    def set_policy(self, policy):
        self.policy = policy
        return self._replace_policy(policy)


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
        if self.drops == len(COURSE) or action not in (-1, 0, 1) or not 0 < dt <= 0.1:
            raise ValueError("Invalid step")
        self.seconds += dt
        old = self.x
        self.x = min(WIDTH - HALF, max(HALF, old + action * 360 * dt))
        self.travel_px += abs(self.x - old)
        if self.x != old:
            self.reversals += int(self.last_direction == -action)
            self.last_direction = action
        self.y += (156 + self.drops * 9) * dt
        if self.y + RADIUS >= PAD_Y:
            self.catches += int(abs(COURSE[self.drops] - self.x) <= HALF)
            self.drops += 1
            self.y = 18


def main(parent=None, policy=None, *, embedded_mode=None, policy_changed=None, quality_changed=None):
    import tkinter as tk
    from tkinter import messagebox
    if __package__:
        from .play_style import PlayStyle
        from .human_input import HumanInputTimeline, format_quality_summary
    else:
        from play_style import PlayStyle
        from human_input import HumanInputTimeline, format_quality_summary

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
        status.set("Local imitation uses only the reviewed Signal Catch demonstration. No external game is controlled.")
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
    pending = None
    previous = 0.0
    session = None
    input_timeline = HumanInputTimeline()
    capture_worker = CanvasCaptureWorker()
    capture_requested_at = None
    keys = set()
    scores = {}
    results = tk.StringVar()
    quality_status = tk.StringVar(value=format_quality_summary(getattr(policy, "teach_quality", None)))
    controller = None
    embedded_start_button = None

    def publish_quality(summary):
        policy.teach_quality = summary
        quality_status.set(format_quality_summary(summary))
        if quality_changed is not None:
            quality_changed(summary)

    def stop(reason):
        nonlocal game, pending, session, capture_requested_at
        if pending is not None:
            try:
                root.after_cancel(pending)
            except tk.TclError:
                pass
            pending = None
        capture_worker.invalidate()
        capture_requested_at = None
        keys.clear()
        if session is not None:
            session.clear()
            session = None
        input_timeline.clear()
        if game is not None:
            status.set(reason)
            game = None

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
        nonlocal pending, previous, capture_requested_at
        pending = None
        if game is None or root.focus_get() is not canvas:
            stop("Paused on focus loss. Start a new round.")
            return
        action = int("Right" in keys) - int("Left" in keys)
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
                    action = policy.predict(observation.dx, observation.dy) or 0
                else:
                    action = input_timeline.sample(
                        observation.captured_at, observation.dx, observation.dy,
                    ).action
                    policy.record(
                        observation.captured_at,
                        observation.dx,
                        observation.dy,
                        action,
                    )
                    publish_quality(input_timeline.quality_summary)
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
                policy.train()
                if policy_changed is not None:
                    policy_changed(policy, "teach_trained")
            results.set("\n".join(f"{m}    {scores.get(m, 'No completed round')}" for m in ("Human", "Teach", "Visual", "Imitation")))
            print(json.dumps(asdict(game)), flush=True)
            stop("Round complete. Replay the same course in either mode.")
            return
        draw()
        pending = root.after(25, tick)

    def start(mode):
        nonlocal game, previous, pending, session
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
        if mode != "Human":
            session = SignalCatchSession()
            session.activate()
        if mode == "Teach":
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
            from .learning_package import load_package, save_package
        else:
            from learning_package import load_package, save_package
        stop("Stopped for data transfer")
        options = dict(parent=root, filetypes=[("Signal Catch ZIP", "*.zip")])
        try:
            if export:
                if not policy.ready:
                    status.set("Train or load a demonstration before exporting.")
                    return
                if not messagebox.askokcancel(
                    "Export demonstration",
                    f"Save {policy.sample_count} samples of movement, timing and relative positions? "
                    "No screenshots or credentials are included. The ZIP is not encrypted.",
                    parent=root,
                ):
                    return
                path = filedialog.asksaveasfilename(
                    **options, defaultextension=".zip", confirmoverwrite=False,
                    title="Export to a new ZIP file",
                )
                if path:
                    save_package(policy, Path(path), quality=getattr(policy, "teach_quality", None))
                    status.set("Demonstration exported.")
            else:
                path = filedialog.askopenfilename(**options)
                if not path:
                    return
                candidate = load_package(Path(path))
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
        explainer = (
            "Teach records arrow-key actions delivered to this in-app canvas. The image observer reads this canvas only."
            if embedded_mode == "Teach" else
            "Imitate predicts from the local PlayStyle model. It does not send input to an external window."
        )
        tk.Label(surface, text=explainer, bg="#101c28", fg="#b7cbd8",
                 wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))
        tk.Label(surface, textvariable=results, height=4, bg="#101c28", fg=PAD, pady=8).pack(anchor="w")
        if embedded_mode == "Teach":
            tk.Label(surface, textvariable=quality_status, bg="#101c28", fg="#87f4ef",
                     wraplength=950, justify="left").pack(anchor="w", pady=(0, 4))

    def replace_policy(candidate):
        nonlocal policy
        stop("Loaded learning data; no round is running.")
        policy = candidate
        publish_quality(getattr(policy, "teach_quality", None))
        scores.clear()
        results.set("")
        if embedded_start_button is not None:
            embedded_start_button.configure(state="normal" if policy.ready or embedded_mode == "Teach" else "disabled")
        return policy
    def key_down(event):
        if event.keysym not in ("Left", "Right"):
            return
        keys.add(event.keysym)
        if game is not None and game.mode == "Teach":
            try:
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
                input_timeline.record_key(event.keysym, False, time.monotonic())
            except ValueError as error:
                stop("Teaching stopped after an invalid input event.")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)

    canvas.bind("<KeyPress>", key_down)
    canvas.bind("<KeyRelease>", key_up)
    canvas.bind("<FocusOut>", lambda _: stop("Focus lost. Start a new round."))
    if standalone:
        root.bind("<Escape>", lambda _: stop("Stopped"))
        root.protocol("WM_DELETE_WINDOW", close)
        root.mainloop()
        return None

    surface.bind("<Escape>", lambda _event: (stop("Stopped"), "break")[1])
    controller = EmbeddedPlayController(
        surface, embedded_mode, policy, start, stop, replace_policy,
    )
    if embedded_start_button is not None and embedded_mode == "Imitation" and not policy.ready:
        embedded_start_button.configure(state="disabled")
    return controller


if __name__ == "__main__":
    main()
