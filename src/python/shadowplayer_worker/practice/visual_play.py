"""ShadowPlayer • Signal Catch. Run this file on Windows with Tk and Pillow.

OpenAI-Codex_vision; embedded-page integration OpenAI-Codex. Supplement inputs by OpenAI-Codex_beta_teach_inputs. Only the game's own canvas is observed and controlled. Joystick conflict evidence by OpenAI-Codex_Source_Code_01.
"""

from __future__ import annotations

# Embedded presentation: OpenAI-Codex_SourceCode04, OpenAI-Codex_SourceCode01

import json
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass
from inspect import Parameter, signature
from math import isfinite
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread

from shadowplayer_worker.devices.input_devices import SOURCE_SHARED_POINTER, SOURCE_STYLUS, SOURCE_TOUCHSCREEN

WIDTH, HEIGHT = 480, 300
PAD_Y, HALF, RADIUS = 268, 32, 9
PAD, SIGNAL = "#87f4ef", "#ffb756"
COURSE = (80, 391, 185, 359, 41, 274, 441, 100, 354, 65)
MAX_FRAME_GAP = 0.1
EMBEDDED_MODES = {"Teach", "Imitation"}
SUPPLEMENT_SOURCES = {
    "manual_keyboard", "manual_pointer", "manual_game_controller", "mixed",
}
SUPPLEMENT_REASONS = {
    "complete", "stop", "escape", "focus", "page", "unavailable",
    "capture", "capacity", "invalid", "close",
}


def _input_settings_window_bounds(screen_width, screen_height):
    """Return a centered, screen-bounded initial input-settings rectangle."""
    if (type(screen_width) is not int or type(screen_height) is not int
            or screen_width <= 0 or screen_height <= 0):
        raise ValueError("Screen dimensions must be positive integers")
    width = min(1280, max(1, screen_width - 32))
    height = min(730, max(1, screen_height - 64))
    return (
        width, height,
        max(0, (screen_width - width) // 2),
        max(0, (screen_height - height) // 2),
    )


# OpenAI-Codex_SourceCode04
def _input_settings_vertical_scroll_args(*args):
    """Keep the scrollbar's line step on the Teach settings pixel canvas."""
    if len(args) == 3 and args[0] == "scroll" and args[2] == "units":
        return args[0], int(args[1]) * 24, args[2]
    return args


# Signature: OpenAI-Codex


def _is_finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(float(value))
    except OverflowError:
        return False


def _capture_timestamp_is_valid(requested_at, captured_at, observed_at):
    """Require a finite capture time inside its request and response interval."""
    if not all(_is_finite_number(value)
               for value in (requested_at, captured_at, observed_at)):
        return False
    return requested_at <= captured_at <= observed_at


class _SupplementRound:
    """Hold bounded, in-memory rows for one explicitly started Teach supplement."""

    CAPACITY = 2048

    def __init__(self, round_id, base_revision):
        if type(round_id) is not int or round_id <= 0:
            raise ValueError("Supplement round ID must be a positive integer")
        if (type(base_revision) is not int or not 0 <= base_revision <= 2_147_483_647):
            raise ValueError("Supplement base revision must be a nonnegative integer")
        self.round_id = round_id
        self.base_revision = base_revision
        self.rows = []
        self.sample_sources = []
        self.omitted_count = 0
        self.segment_starts = []
        self._new_segment = True
        self._first_capture = None
        self._last_capture = None

    @property
    def full(self):
        return len(self.rows) + self.omitted_count >= self.CAPACITY

    @property
    def last_capture_at(self):
        return self._last_capture

    def append(self, captured_at, dx, dy, action, source_category):
        if not _is_finite_number(captured_at):
            raise ValueError("Supplement capture time must be finite")
        if any(not _is_finite_number(value) for value in (dx, dy)):
            raise ValueError("Supplement coordinates must be finite")
        if not -WIDTH <= dx <= WIDTH or not 0 <= dy <= HEIGHT:
            raise ValueError("Supplement coordinates are outside the canvas range")
        if (type(action) is int and action not in (-1, 0, 1)):
            raise ValueError("Discrete supplement actions must be -1, 0 or 1")
        if (type(action) is float
                and (not isfinite(action) or not -1 <= action <= 1)):
            raise ValueError("Continuous supplement actions must be finite and between -1 and 1")
        if type(action) not in (int, float):
            raise ValueError("Supplement actions must preserve a numeric action type")
        if type(source_category) is not str or source_category not in SUPPLEMENT_SOURCES:
            raise ValueError("Supplement rows require a known input source")
        if self.full:
            raise OverflowError("Supplement round reached its row capacity")

        capture_time = float(captured_at)
        if self._first_capture is None:
            relative_seconds = 0.0
            self._first_capture = capture_time
        else:
            relative_seconds = capture_time - self._first_capture
            if relative_seconds <= self.rows[-1][0]:
                raise ValueError("Supplement capture times must increase")
        if not _is_finite_number(relative_seconds) or relative_seconds > 3600:
            raise ValueError("Supplement round exceeded one hour")

        if self._new_segment:
            self.segment_starts.append(len(self.rows))
            self._new_segment = False
        self.rows.append((relative_seconds, float(dx), float(dy), action))
        self.sample_sources.append(source_category)
        self._last_capture = capture_time

    def omit_observation(self):
        if self.full:
            raise OverflowError("Supplement round reached its row capacity")
        self.omitted_count += 1
        self._new_segment = True

    def clear(self):
        self.rows.clear()
        self.sample_sources.clear()
        self.omitted_count = 0
        self.segment_starts.clear()
        self._new_segment = True
        self._first_capture = None
        self._last_capture = None

    def outcome(self, reason, quality=()):
        if reason not in SUPPLEMENT_REASONS:
            raise ValueError("Supplement stop reason is unsupported")
        if reason == "complete":
            completed = True
        else:
            completed = False
        if self.omitted_count:
            quality = ()
        if quality:
            quality = dict(quality)
            quality["direction_labels"] = sum(
                action != 0 for _timestamp, _dx, _dy, action in self.rows
            )
            quality = tuple(sorted(quality.items()))
        else:
            quality = ()
        return _make_teach_round_outcome(
            self.round_id, self.base_revision, tuple(self.rows),
            tuple(self.sample_sources), completed, reason, quality,
            self.omitted_count, tuple(self.segment_starts),
        )


def _make_teach_round_outcome(round_id, base_revision, rows, sample_sources,
                              completed, reason, quality, omitted_count=0,
                              segment_starts=()):
    from shadowplayer_worker.teaching.teach_rounds import TeachRoundOutcome
    return TeachRoundOutcome(
        round_id, base_revision, rows, sample_sources, completed, reason, quality,
        omitted_count, segment_starts,
    )


def _supplement_stop_reason(reason):
    """Map a host stop message to the bounded supplement outcome vocabulary."""
    value = str(reason).strip().casefold()
    if "escape" in value or value in {"esc", "stopped by esc"}:
        return "escape"
    if "focus" in value or "blur" in value:
        return "focus"
    if any(word in value for word in ("page", "navigation", "navigate", "unmount")):
        return "page"
    if any(word in value for word in ("close", "closed", "destroy")):
        return "close"
    if any(word in value for word in ("unavailable", "no input source", "source invalid")):
        return "unavailable"
    if any(word in value for word in ("capacity", "maximum rows", "too many samples")):
        return "capacity"
    if any(word in value for word in ("invalid", "corrupt")):
        return "invalid"
    if any(word in value for word in ("capture", "frame", "observation")):
        return "capture"
    return "stop"


class EmbeddedPlayController:
    """Expose a bounded Teach or Imitate view to the main app shell."""

    def __init__(self, widget, mode, policy, start, stop, replace_policy,
                 refresh_policy_state=None, start_supplement=None,
                 get_supplement_active=None, get_policy=None, get_round_active=None):
        if mode not in EMBEDDED_MODES:
            raise ValueError("Embedded Signal Catch pages support Teach or Imitation")
        self.widget = widget
        self.mode = mode
        self.policy = policy
        self._start = start
        self._stop = stop
        self._replace_policy = replace_policy
        self._refresh_policy_state = refresh_policy_state
        self._start_supplement = start_supplement
        self._get_supplement_active = get_supplement_active
        self._get_policy = get_policy
        self._get_round_active = get_round_active
        self._policy_transaction_active = False
        self._policy_transaction_failed = False

    def start(self):
        self._require_policy_controller_usable()
        return self._start(self.mode)

    def stop(self, reason="Stopped"):
        return self._stop(reason)

    def start_supplement(self, round_id: int, base_revision: int) -> bool:
        if self._policy_transaction_failed:
            self._require_policy_controller_usable()
        if self._policy_transaction_active:
            return False
        if self.mode != "Teach" or not callable(self._start_supplement):
            return False
        return bool(self._start_supplement(round_id, base_revision))

    @property
    def round_active(self) -> bool | None:
        """Read round activity without treating missing evidence as idle."""
        if not callable(self._get_round_active):
            return None
        try:
            active = self._get_round_active()
        except Exception:
            return None
        return active if type(active) is bool else None

    @property
    def supplement_active(self):
        if not callable(self._get_supplement_active):
            return False
        return bool(self._get_supplement_active())

    def set_policy(self, policy):
        if self._policy_transaction_failed:
            self._require_policy_controller_usable()
        if self._policy_transaction_active:
            return False
        if self.supplement_active:
            return False
        if policy is not self.policy and callable(getattr(policy, "reset", None)):
            policy.reset()
        self.policy = policy
        result = self._replace_policy(policy)
        self.refresh_policy_state()
        return result

    # OpenAI-Codex_beta_controller
    def replace_policy_transactionally(self, candidate) -> bool:
        """Replace the active policy or restore the prior host policy on failure."""
        if self._policy_transaction_failed:
            self._require_policy_controller_usable()
        if self._policy_transaction_active:
            return False
        try:
            if self.supplement_active:
                return False
        except Exception:
            return False

        previous_policy = self.policy
        has_host_policy_getter = callable(self._get_policy)
        if has_host_policy_getter:
            try:
                host_policy = self._get_policy()
            except Exception:
                return False
            if host_policy is not previous_policy:
                self._disable_policy_controller(
                    "The host policy was already out of sync; the controller is disabled."
                )
                raise RuntimeError(
                    "The host policy was already out of sync; the controller is disabled."
                )
        if candidate is previous_policy:
            return True

        self._policy_transaction_active = True
        try:
            try:
                result = self._replace_policy(candidate)
                if result is not False:
                    if has_host_policy_getter and self._get_policy() is not candidate:
                        raise RuntimeError("The host did not publish the candidate policy.")
                    if self.policy is not previous_policy:
                        raise RuntimeError("The controller policy changed during replacement.")
                    if self.supplement_active:
                        raise RuntimeError("A Teach supplement became active during replacement.")
                    self.policy = candidate
                    refreshed = self.refresh_policy_state()
                    if refreshed is not False:
                        if has_host_policy_getter and self._get_policy() is not candidate:
                            raise RuntimeError("The host policy changed during refresh.")
                        if self.policy is not candidate:
                            raise RuntimeError("The controller policy changed during refresh.")
                        return True
            except Exception:
                pass

            self.policy = previous_policy
            try:
                restored = self._replace_policy(previous_policy)
                if restored is False:
                    raise RuntimeError("The host rejected restoration of the previous policy.")
                if has_host_policy_getter:
                    if self._get_policy() is not previous_policy:
                        raise RuntimeError("The host policy reference was not restored.")
                elif restored is not previous_policy:
                    raise RuntimeError("The host did not confirm the previous policy reference.")
                refreshed = self.refresh_policy_state()
                if refreshed is False:
                    raise RuntimeError("The previous policy state could not be refreshed.")
                if has_host_policy_getter and self._get_policy() is not previous_policy:
                    raise RuntimeError("The host policy changed during restoration refresh.")
                if self.policy is not previous_policy:
                    raise RuntimeError("The controller policy changed during restoration.")
            except Exception as restore_error:
                self._disable_policy_controller(
                    "Policy replacement could not be rolled back; the controller is disabled."
                )
                raise RuntimeError(
                    "Policy replacement could not be rolled back; the controller is disabled."
                ) from restore_error
            return False
        finally:
            self._policy_transaction_active = False

    def _disable_policy_controller(self, reason):
        self._policy_transaction_failed = True
        try:
            self._stop(reason)
        except Exception:
            pass
        try:
            self.refresh_policy_state()
        except Exception:
            pass

    def _require_policy_controller_usable(self):
        if self._policy_transaction_failed:
            raise RuntimeError("The policy controller is disabled after a failed replacement.")
        if self._policy_transaction_active:
            raise RuntimeError("A policy replacement is still in progress.")

    def refresh_policy_state(self):
        """Refresh availability controls after an in-place policy update."""
        if callable(self._refresh_policy_state):
            return self._refresh_policy_state()
        return None


class _TeachDemonstrationHandoff:
    """Publish bounded Teach rows and their gaps once when the round stops."""

    def __init__(self):
        self.begin_round()

    def begin_round(self):
        self._published = False
        self.omitted_count = 0
        self.segment_starts = []
        self.sample_sources = []
        self._new_segment = True

    def clear_observations(self):
        """Release the bounded observation metadata after the round stops."""
        self.sample_sources.clear()
        self.segment_starts.clear()
        self.omitted_count = 0
        self._new_segment = True

    @property
    def full(self):
        return len(self.sample_sources) + self.omitted_count >= 2048

    def observe(self, source_category):
        if self.full:
            raise OverflowError("Teach round reached its observation capacity")
        if source_category is None:
            self.omitted_count += 1
            self._new_segment = True
            return
        if source_category not in SUPPLEMENT_SOURCES:
            raise ValueError("Teach observation source is invalid")
        if self._new_segment:
            self.segment_starts.append(len(self.sample_sources))
            self._new_segment = False
        self.sample_sources.append(source_category)

    @property
    def counts(self):
        return (len(self.sample_sources) + self.omitted_count,
                len(self.sample_sources), self.omitted_count)

    def publish(self, game, policy, callback, source_category, *, completed):
        if (game is None or game.mode != "Teach" or self._published
                or not callable(callback)):
            return False
        rows = tuple(policy.recorded_samples())
        observed = len(self.sample_sources) + self.omitted_count
        if observed and len(rows) != len(self.sample_sources):
            raise ValueError("Teach rows do not match retained observations")
        if not rows and not observed:
            return False
        options = {"completed": bool(completed)}
        if observed:
            metadata = {
                "sample_sources": tuple(self.sample_sources),
                "omitted_count": self.omitted_count,
                "segment_starts": tuple(self.segment_starts),
            }
            try:
                parameters = signature(callback).parameters
            except (TypeError, ValueError):
                parameters = {}
            accepts_keywords = any(p.kind == Parameter.VAR_KEYWORD
                                   for p in parameters.values())
            options.update((key, value) for key, value in metadata.items()
                           if accepts_keywords or key in parameters)
            if self.omitted_count and not all(key in options for key in metadata):
                self._published = True
                raise ValueError("The review callback cannot preserve uncertain intervals")
            if not rows and "omitted_count" not in options:
                return False
        self._published = True
        callback(policy, rows, source_category, **options)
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


def marker_bounds(frame):
    """Return the same half-open marker bounds used by the canvas observer."""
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
        return left, top, right, bottom

    return (center(SIGNAL, 14, 22, 14, 22, 0.5, 0.9),
            center(PAD, 60, 68, 8, 14, 0.75, 1.0))


def _marker_centers(frame):
    """Return marker centers from one canvas image without retaining its pixels."""
    signal, paddle = marker_bounds(frame)
    return ((signal[0] + signal[2]) / 2, (signal[1] + signal[3]) / 2,
            (paddle[0] + paddle[2]) / 2, (paddle[1] + paddle[3]) / 2)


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
    reason = None
    if callable(temporal_observe) and not callable(predict):
        if timestamp is None:
            raise UnsupportedImitationAction(
                "Imitate stopped: this temporal policy requires sequential observations."
            )
        action = temporal_observe(timestamp, dx, dy)
    else:
        explain = getattr(policy, "predict_supported_with_reason", None)
        if callable(explain):
            action, reason = explain(dx, dy)
        else:
            supported_predict = getattr(policy, "predict_supported", None)
            action = (supported_predict(dx, dy) if callable(supported_predict)
                      else predict(dx, dy) if callable(predict) else None)
    if action is None:
        guidance = {
            "untrained": "The selected strategy has not been trained.",
            "insufficient_support": "There are too few nearby examples for this observation.",
            "conflicting_actions": "Nearby examples suggest conflicting actions.",
        }.get(reason, "The selected strategy has no evidence for this observation.")
        raise UnsupportedImitationAction(
            "Imitate stopped: the selected model has no supported action for this observation. "
            f"{guidance} Return to Teach to record relevant examples. "
            "Unknown is not treated as neutral."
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


def _control_contributor_sources(source_values):
    """Select active input sources, or all valid neutral sources when idle."""
    try:
        pairs = tuple(source_values)
    except TypeError as error:
        raise ValueError("Control source values must be iterable") from error
    for pair in pairs:
        if (type(pair) not in (tuple, list) or len(pair) != 2
                or type(pair[0]) is not str
                or type(pair[1]) not in (int, float)
                or not isfinite(pair[1]) or not -1 <= pair[1] <= 1):
            raise ValueError("Control source values are invalid")
    active = frozenset(source for source, value in pairs if value != 0)
    sources = active or frozenset(source for source, _value in pairs)
    return sources, active


def _supplement_source_category(sources):
    """Mark simultaneous contributing source types as mixed, even within one family."""
    try:
        selected = frozenset(sources)
    except TypeError as error:
        raise ValueError("Input sources must be iterable") from error
    category = input_source_category(selected)
    if category == "unknown":
        return category
    return "mixed" if len(selected) > 1 else category


def _selected_continuous_values(values, enabled, unavailable, *, active, has_control):
    """Keep only observed values from selected, available continuous sources."""
    selected = set(enabled) - set(unavailable)
    return tuple((source, value) for source, value in values if source in selected)


def _continuous_input_evidence(source_values, *, pointer_conflict=False):
    """Keep only direction bits and whether a continuous source was observed."""
    if type(pointer_conflict) is not bool:
        raise ValueError("Pointer conflict evidence is invalid")
    directions = 3 if pointer_conflict else 0
    present = False
    for source, value in source_values:
        if source == "Keyboard":
            continue
        if not _is_finite_number(value) or not -1 <= value <= 1:
            raise ValueError("Continuous input evidence is invalid")
        present = True
        directions |= 1 if value < 0 else 2 if value > 0 else 0
    return directions, present


def _record_teach_input_evidence(timed_controls, input_session, timestamp, control,
                                 sources, active_sources, *, has_control):
    """Record bounded input evidence from one device-session snapshot."""
    release_reader = getattr(input_session, "consume_teach_pointer_release_values", None)
    pointer_release_values = release_reader(timestamp) if callable(release_reader) else ()
    evidence_values = tuple(input_session.last_control_values) + tuple(pointer_release_values)
    continuous_values = _selected_continuous_values(
        evidence_values, input_session.enabled_sources,
        input_session.unavailable_sources, active=input_session.active,
        has_control=has_control,
    )
    directions, present = _continuous_input_evidence(
        continuous_values,
        pointer_conflict=(input_session.last_pointer_conflict
                          or getattr(input_session, "last_joystick_conflict", False)),
    )
    teach_sources = set(sources)
    teach_sources.update(
        source for source, _value in pointer_release_values
        if source in input_session.enabled_sources
        and source not in input_session.unavailable_sources
    )
    timed_controls.record(
        timestamp, control, teach_sources, active_sources=active_sources,
        continuous_directions=directions, continuous_present=present,
    )
    return directions, present


def _teach_sample_label(aligned, control, sources, active_sources,
                        continuous_directions, continuous_present, start_directions,
                        continuous_overlap=False):
    """Return a typed label and source only when this observation is supported."""
    if aligned.ambiguous_short_press_interval_skipped or not sources:
        return None
    keyboard_direction = 1 if aligned.action < 0 else 2 if aligned.action > 0 else 0
    opposite = 2 if keyboard_direction == 1 else 1 if keyboard_direction == 2 else 0
    if continuous_overlap or (opposite and continuous_directions & opposite):
        return None
    continuous_active = bool(set(active_sources) - {"Keyboard"})
    if continuous_active:
        if control is None or not _is_finite_number(control) or control == 0:
            return None
        contributors = set(sources)
        if keyboard_direction:
            contributors.add("Keyboard")
        category = _supplement_source_category(contributors)
        return None if category == "unknown" else (float(control), category)
    if continuous_directions and not start_directions:
        return None
    if keyboard_direction:
        return aligned.action, "manual_keyboard"
    category = _supplement_source_category(sources)
    if category == "unknown":
        return None
    if continuous_present and set(sources) - {"Keyboard"}:
        return 0.0, category
    if "Keyboard" in sources:
        return 0, "manual_keyboard"
    return None


# OpenAI-Codex_SourceCode04
_TEACH_AXIS_STATUS_REASONS = frozenset((
    "connected (selected axis unavailable)",
    "connected (six-axis limit; extra axes unavailable)",
    "connected (selected axis unavailable; six-axis limit; extra axes unavailable)",
    "unavailable (no controls mapped; six-axis limit; extra axes unavailable)",
    "unavailable (no controls mapped)",
))
_TEACH_INPUT_STATUS_PREFIX = "Input status · "


def _teach_input_status_source(statuses):
    """Snapshot the reported reasons before stopping clears the input session."""
    if not statuses:
        return None
    return _TEACH_INPUT_STATUS_PREFIX + "\n".join(
        f"{name}: {value}" for name, value in sorted(statuses.items())
    )


def _teach_input_status_text(source, code=None):
    """Translate fixed device warnings while preserving other reported statuses."""
    from shadowplayer_worker.app.training_ui import training_text
    from shadowplayer_worker.devices.input_devices import PEN_RECONNECT_STATUS, TOUCHSCREEN_RECONNECT_STATUS

    if not source.startswith(_TEACH_INPUT_STATUS_PREFIX):
        return training_text(source, code)
    rows = []
    for row in source.removeprefix(_TEACH_INPUT_STATUS_PREFIX).split("\n"):
        name, _, value = row.partition(": ")
        # OpenAI-Codex_SourceCode04: translate only exact source and message pairs.
        if ((name == "touchscreen" and value == TOUCHSCREEN_RECONNECT_STATUS)
                or (name == "stylus" and value == PEN_RECONNECT_STATUS)):
            rows.append(training_text(value, code))
            continue
        reason, _, slot = value.partition(" · ")
        if not slot or reason not in _TEACH_AXIS_STATUS_REASONS:
            rows.append(row)
            continue
        label, _, number = slot.rpartition(" ")
        if label in ("Linux joystick slot", "WinMM slot"):
            slot = training_text(label + " {0}", code).format(number)
        rows.append(f"{training_text(name, code)}: {training_text(reason, code)} · {slot}")
    return training_text("Input status · {0}", code).format(" · ".join(rows))


def format_teach_sampling_status(observations, retained, omitted):
    """Describe capture and training counts without exposing input events."""
    return (f"Observed {observations} frames. Kept {retained} learning rows. "
            f"Skipped {omitted} uncertain intervals.")


def _advance_teach_step(game, label, aligned_control, elapsed):
    """Advance once using the captured label or the selected control at capture."""
    action = label[0] if label is not None else (
        aligned_control if aligned_control is not None else 0
    )
    game.advance(action, elapsed)


def _supplement_action(continuous_control, keyboard_action, *, short_press=False):
    """Keep continuous values exact; use a keyboard tap only from confirmed neutral."""
    if continuous_control is None:
        return keyboard_action
    if continuous_control != 0:
        return continuous_control
    if short_press and keyboard_action in (-1, 1):
        return float(keyboard_action)
    return 0.0


def _has_unopposed_keyboard_tap(taps, action, previous_capture, captured_at,
                               control_history):
    """Accept a completed physical key tap only when no other source was active."""
    if action not in (-1, 1):
        return False
    expected_key = "Right" if action == 1 else "Left"
    for pressed_at, released_at, key in taps:
        if key != expected_key or released_at > captured_at:
            continue
        if previous_capture is not None and pressed_at <= previous_capture:
            continue
        active = control_history.active_sources_between(pressed_at, captured_at)
        if not (active - {"Keyboard"}):
            return True
    return False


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
    """Describe the selected strategy and the evidence needed to start it."""
    name = getattr(policy, "strategy_name", None)
    if type(name) is not str or not name:
        name = {
            "manual_keyboard": "Recorded keyboard source policy",
            "manual_pointer": "Recorded pointer source policy",
            "manual_game_controller": "Recorded game controller source policy",
        }.get(getattr(policy, "source_category", None), "PlayStyle nearest-neighbor")
    if getattr(policy, "ready", False):
        return (f"{name} is ready for in-app imitation. Choose Start Imitate to begin. "
                "The round score measures catches. A prediction can still stop when examples do not support it.")
    if getattr(policy, "strategy_name", None):
        return (f"{name} has no available compatible model. Load a compatible learning ZIP "
                "or choose a strategy explicitly. The app selects no other strategy automatically.")
    count = getattr(policy, "sample_count", 0)
    minimum = getattr(policy, "MIN_SAMPLES", 12)
    if type(count) is int and type(minimum) is int and count < minimum:
        return (f"{name} is untrained. {count} of at least {minimum} examples are recorded. "
                "Return to Teach and complete a round with varied actions.")
    samples = getattr(policy, "recorded_samples", None)
    if callable(samples) and len({row[3] for row in samples()}) < 2:
        return (f"{name} needs at least two different actions. "
                "Return to Teach and complete a round with varied actions.")
    return (f"{name} has no trained model yet. Complete a varied Teach round "
            "or load a learning ZIP.")


# OpenAI-Codex_SourceCode01: direct an undertrained Teach round to safe next steps.
def embedded_untrained_teach_summary(policy):
    """Describe an embedded Teach round that recorded samples without training a model."""
    count = policy.sample_count
    if count < policy.MIN_SAMPLES:
        reason = "PlayStyle is untrained. {0} of at least {1} examples are recorded.".format(
            count, policy.MIN_SAMPLES,
        )
    elif len({row[3] for row in policy.recorded_samples()}) < 2:
        reason = "PlayStyle needs at least two different actions."
    else:
        reason = "PlayStyle has no trained model yet."
    follow_up = (
        "The sample limit is reached. Review your samples in Learning data before recording again."
        if count >= policy.CAPACITY else
        "Keep your samples. Choose Start supplementary Teach… to add varied actions, then review the round."
    )
    return "\n".join((
        "Round complete. The score shows catches for this round. PlayStyle is not ready.",
        reason,
        follow_up,
    ))


def embedded_learning_guide(mode):
    """Return instructions for the existing in-app learning pages."""
    # OpenAI-Codex_SourceCode01: explain readiness before offering the model ZIP.
    if mode == "Teach":
        return (
            "Start Teach asks before replacing samples. Scores count catches. "
            "If PlayStyle is untrained and space remains, choose Start supplementary Teach… for varied actions. "
            "Pending samples enter the model only after you review and confirm the whole round. "
            "To export the Signal Catch model ZIP, PlayStyle must be ready. "
            "In Learning data, select Learning data or Model (included in learning ZIP), "
            "then choose Export selected… before closing the app to keep a local copy."
        )
    if mode == "Imitation":
        return (
            "Imitate uses only the selected, ready strategy on the in-app canvas. "
            "Pending samples do not change the model until confirmed. "
            "Open Learning data to load or export a ZIP. "
            "To export the Signal Catch model ZIP, PlayStyle must be ready."
        )
    raise ValueError("Unsupported embedded learning page")


def embedded_learning_links(mode):
    """Return navigation labels and page IDs without starting an operation."""
    if mode == "Teach":
        return (("Open Imitate", "imitate"), ("Open Learning data", "learning_data"))
    if mode == "Imitation":
        return (("Open Teach", "teach"), ("Open Learning data", "learning_data"))
    raise ValueError("Unsupported embedded learning page")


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


# OpenAI-Codex_SourceCode03: retire the owned worker without blocking Tk.
class CanvasCaptureWorker:
    """Capture only a requested canvas handle without blocking the Tk event loop."""

    def __init__(self, capture=None):
        if capture is not None and not callable(capture):
            raise TypeError("Canvas capture must be callable")
        self._capture = capture if capture is not None else self._capture_window
        self._requests = Queue(maxsize=1)
        self._results = Queue(maxsize=1)
        self._lock = Lock()
        self._thread = None
        self._wake = Event()
        self._generation = 0
        self._busy = False
        self._retiring = False
        self._closed = False

    @staticmethod
    def _capture_window(window_handle, _expected_size=None):
        from PIL import ImageGrab

        return ImageGrab.grab(window=window_handle)

    @staticmethod
    def _close_frame(frame):
        close = getattr(frame, "close", None)
        if callable(close):
            close()

    @classmethod
    def _release_discarded_frame(cls, frame):
        # OpenAI-Codex_SourceCode03: cleanup must not interrupt window shutdown.
        try:
            cls._close_frame(frame)
        except Exception:
            try:
                print("Signal Catch frame cleanup failed.", file=sys.stderr)
            except Exception:
                pass

    def request(self, window_handle, expected_size=None):
        if expected_size is not None and (
                type(expected_size) is not tuple or len(expected_size) != 2
                or any(type(value) is not int or value <= 0 for value in expected_size)
                or expected_size[0] > 8192 or expected_size[1] > 8192
                or expected_size[0] * expected_size[1] > 16_777_216):
            raise ValueError("Expected canvas size is invalid")
        with self._lock:
            if self._closed or self._busy:
                return False
            self._busy = True
            self._retiring = False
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
                self._requests.put_nowait((generation, window_handle, expected_size))
            except Full:
                self._busy = False
                return False
            self._wake.set()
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
        """Discard this generation and retire the idle worker; allow a later request."""
        self._retire(permanent=False)

    def close(self):
        """Permanently reject requests and wake the worker without joining it."""
        self._retire(permanent=True)

    def _retire(self, *, permanent):
        frames = []
        with self._lock:
            if self._closed:
                return
            self._closed = permanent
            self._generation += 1
            self._retiring = True
            self._wake.set()
            while True:
                try:
                    result = self._results.get_nowait()
                except Empty:
                    break
                frames.append(result[1])
        for frame in frames:
            self._release_discarded_frame(frame)

    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                try:
                    request = self._requests.get_nowait()
                except Empty:
                    if self._closed or self._retiring:
                        self._thread = None
                        return
                    continue
                generation, window_handle, expected_size = request
                if self._closed or generation != self._generation:
                    self._busy = False
                    if self._closed or self._retiring:
                        self._thread = None
                        return
                    continue

            frame = None
            error = None
            try:
                if expected_size is None:
                    frame = self._capture(window_handle)
                else:
                    frame = self._capture(window_handle, expected_size)
                    if frame is None or getattr(frame, "size", None) != expected_size:
                        try:
                            self._close_frame(frame)
                        finally:
                            frame = None
                        raise ValueError("Canvas capture size did not match the current widget")
            except Exception as caught:
                error = f"{type(caught).__name__}: {caught}"
            captured_at = time.monotonic()

            discard = False
            with self._lock:
                if self._closed or generation != self._generation:
                    discard = True
                else:
                    try:
                        self._results.put_nowait((generation, frame, captured_at, error))
                    except Full:
                        discard = True
                if not discard:
                    frame = None
                    self._busy = False
            if not discard:
                continue
            self._release_discarded_frame(frame)
            frame = None
            with self._lock:
                self._busy = False
                retiring = self._closed or self._retiring
                if retiring:
                    self._thread = None
            if retiring:
                return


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
         quality_changed=None, demonstration_changed=None, supplement_finished=None,
         navigate_to_page=None, round_stopped=None, canvas_capture=None,
         on_teach_round_started=None, on_activity_changed=None):
    import tkinter as tk
    from tkinter import messagebox, ttk
    from shadowplayer_worker.app.locale_practice import JOYSTICK_AXIS_GUIDANCE
    from shadowplayer_worker.app.training_ui import (
        bind_training_canvas_focus, bind_training_columns, bind_training_scroll,
        bind_training_text, bind_training_variable, bind_training_wrap, training_canvas_frame,
        training_font, training_palette, training_score_text, training_text,
    )
    from shadowplayer_worker.learning.play_style import PlayStyle
    from shadowplayer_worker.devices.human_input import HumanInputTimeline, format_quality_summary
    from shadowplayer_worker.devices.input_devices import (
        AxisCalibration, InputDeviceSession, JOYSTICK_AXES, JOYSTICK_SOURCES,
        JoystickBinding, PointerInput, SOURCE_KEYBOARD, SOURCE_SHARED_POINTER,
        SOURCE_STYLUS, SOURCE_TOUCHSCREEN, SUPPORTED_SOURCES,
        TimedControlHistory, Win32CanvasPointerBridge, combine_controls,
    )

    if parent is None and embedded_mode is not None:
        raise ValueError("An embedded mode requires its parent frame")
    if parent is not None and embedded_mode not in EMBEDDED_MODES:
        raise ValueError("An embedded Teach or Imitation page requires its parent frame")
    if canvas_capture is not None and not callable(canvas_capture):
        raise TypeError("canvas_capture must be a callable Linux canvas capture adapter")
    policy = policy if policy is not None else PlayStyle()
    standalone = parent is None
    root = tk.Tk() if standalone else parent.winfo_toplevel()
    def start_embedded_play():
        try:
            return controller.start()
        except RuntimeError:
            status.set("This controller is disabled because its policy could not be restored safely.")
            refresh_embedded_start_button()
            return False

    if standalone:
        root.title("ShadowPlayer  /  Signal Catch")
        root.resizable(False, False)
        root.configure(bg="#101c28")
        surface = root
    else:
        surface = tk.Frame(parent, bg=training_palette()["panel"], padx=20, pady=18)
        surface.pack(fill="both", expand=True)

    def page_label(parent, *, text=None, textvariable=None, role="body", colour="text", wrap=False,
                   renderer=training_text):
        if standalone:
            return tk.Label(parent, text=text or "", textvariable=textvariable,
                            fg="white", bg="#101c28", justify="left",
                            font=("Segoe UI", 16 if role == "title" else 11, "bold"),
                            wraplength=950 if wrap else 0)
        palette = training_palette()
        label = tk.Label(parent, text=text or "", textvariable=textvariable,
                         fg=palette[colour], bg=palette["panel"],
                         font=training_font(root, role), justify="left")
        if textvariable is not None:
            bind_training_variable(label, textvariable, role, renderer)
        else:
            bind_training_text(label, text or "", font_role=role)
        if wrap:
            bind_training_wrap(label, surface, inset=48)
        return label

    def page_button(parent, label, command, *, primary=False):
        palette = training_palette()
        button = tk.Button(
            parent, text=label, command=command, takefocus=True,
            bg=palette["accent"] if primary else palette["raised"],
            fg=palette["accent_ink"] if primary else palette["text"],
            activebackground=palette["accent_active"], activeforeground=palette["accent_ink"],
            disabledforeground=palette["disabled"], highlightcolor=palette["focus"],
            highlightbackground=palette["border"], highlightthickness=2,
            font=training_font(root, "section" if primary else "body"), padx=10, pady=5,
        )
        bind_training_wrap(button, surface, inset=80)
        return bind_training_text(button, label, font_role="section" if primary else "body")

    mode_title = ("Signal Catch" if standalone else
                  "Teach · Signal Catch" if embedded_mode == "Teach" else "Imitate · Signal Catch")
    mode_heading = tk.StringVar(value=mode_title)
    page_label(surface, textvariable=mode_heading, role="title").pack(anchor="w", pady=8)
    status = tk.StringVar(value="Catch the gold signals  •  Choose a mode")
    if embedded_mode == "Teach":
        status.set("Ready to choose a Teach round on the in-app canvas.")
    elif embedded_mode == "Imitation":
        status.set("Choose Start Imitate when the selected strategy is ready.")
    page_label(surface, textvariable=status, role="section", wrap=True).pack(fill="x", anchor="w", pady=8)
    guidance_status = None
    if not standalone:
        guidance_status = tk.StringVar(value=(
            embedded_learning_guide(embedded_mode) if embedded_mode == "Teach"
            else imitation_policy_description(policy) + "\n" + embedded_learning_guide(embedded_mode)
        ))
        page_label(surface, textvariable=guidance_status, colour="muted", wrap=True).pack(
            fill="x", anchor="w", pady=(0, 4),
        )
    controls = tk.Frame(surface, bg="#101c28" if standalone else training_palette()["panel"])
    if standalone:
        canvas_parent = surface
    else:
        controls.pack(fill="x", anchor="w", pady=8)
        if callable(navigate_to_page):
            navigation = tk.Frame(surface, bg=training_palette()["panel"])
            navigation.pack(fill="x", anchor="w", pady=(0, 4))
            links = [
                page_button(navigation, label, lambda target=page: navigate_to_page(target))
                for label, page in embedded_learning_links(embedded_mode)
            ]
            bind_training_columns(surface, links, maximum=2, inset=48)
        canvas_parent = training_canvas_frame(surface, tk)
    canvas = tk.Canvas(canvas_parent, width=WIDTH, height=HEIGHT, bg="#08121e",
                       highlightthickness=0, bd=0)
    canvas.pack(anchor="w", pady=(4, 0) if standalone else 0)
    for x in range(0, WIDTH, 40):
        canvas.create_line(x, 0, x, HEIGHT, fill="#132638")
    for y in range(0, HEIGHT, 40):
        canvas.create_line(0, y, WIDTH, y, fill="#132638")
    canvas.create_line(0, PAD_Y, WIDTH, PAD_Y, fill="#376071", dash=(4, 6))
    pad = canvas.create_rectangle(208, PAD_Y, 272, PAD_Y + 11, fill=PAD, outline="")
    orb = canvas.create_oval(71, 9, 89, 27, fill=SIGNAL, outline="")
    if standalone:
        controls.pack(pady=8)
    game = None
    teach_handoff = _TeachDemonstrationHandoff()
    supplement_round = None
    notifying_activity = False
    pending = None
    previous = 0.0
    session = None
    input_timeline = HumanInputTimeline()
    input_session = InputDeviceSession()
    capture_worker = CanvasCaptureWorker(capture=canvas_capture)
    capture_requested_at = None
    keys = set()
    keyboard_keys = set()
    scores = {}
    results = tk.StringVar()
    quality_status = tk.StringVar(value=format_quality_summary(getattr(policy, "teach_quality", None)))
    controller = None
    embedded_start_button = None
    input_status = tk.StringVar(
        value="Keyboard arrows are available. Additional device inputs are off."
    )
    latest_device_control = None
    last_device_poll_at = 0.0
    timed_controls = TimedControlHistory()
    input_diagnostic = None

    def canvas_has_focus():
        try:
            return root.focus_get() is canvas
        except tk.TclError:
            return False

    def current_continuous_values():
        return _selected_continuous_values(
            input_session.last_control_values, input_session.enabled_sources,
            input_session.unavailable_sources, active=input_session.active,
            has_control=latest_device_control is not None,
        )

    def current_teach_state():
        keyboard = (int("Right" in keys) - int("Left" in keys)
                    if input_session.keyboard_enabled else 0)
        source_values = []
        if input_session.keyboard_enabled:
            source_values.append((SOURCE_KEYBOARD, keyboard))
        source_values.extend(input_session.last_control_values if input_session.keyboard_enabled
                             else current_continuous_values())
        sources, active_sources = _control_contributor_sources(source_values)
        if latest_device_control is None:
            return keyboard, sources, active_sources
        return combine_controls((keyboard, latest_device_control)), sources, active_sources

    def current_teach_control():
        return current_teach_state()[0]

    def sync_teach_input(control, timestamp, sources=None, active_sources=None):
        if sources is None or active_sources is None:
            _control, current_sources, current_active = current_teach_state()
            if sources is None:
                sources = current_sources
            if active_sources is None:
                active_sources = current_active
        _record_teach_input_evidence(
            timed_controls, input_session, timestamp, control, sources, active_sources,
            has_control=latest_device_control is not None,
        )

    # OpenAI-Codex_SourceCode04: align pointer entry and withdrawal at the event time.
    def sync_pointer_change(previous_revision):
        nonlocal latest_device_control
        if (input_session.pointer_revision != previous_revision
                and game is not None
                and game.mode == "Teach"):
            latest_device_control = input_session.last_control_value
            if not canvas_has_focus():
                return
            control, sources, active_sources = current_teach_state()
            sync_teach_input(
                control, input_session.last_control_at, sources, active_sources,
            )

    def shared_pointer_is_inside_canvas(x, y):
        return (canvas_has_focus()
                and 0 <= x < min(WIDTH, canvas.winfo_width())
                and 0 <= y < min(HEIGHT, canvas.winfo_height()))

    def cancel_canvas_shared_pointer(_event=None):
        if not input_session.active or SOURCE_SHARED_POINTER not in input_session.enabled_sources:
            return
        previous_revision = input_session.pointer_revision
        input_session.cancel_shared_pointer()
        sync_pointer_change(previous_revision)

    def receive_supplement_pointer(event):
        if (isinstance(event, PointerInput) and event.source in ("mouse", "touchpad")
                and event.contact and not shared_pointer_is_inside_canvas(event.x, event.y)):
            cancel_canvas_shared_pointer()
            return
        previous_revision = input_session.pointer_revision
        input_session.receive_pointer(event)
        sync_pointer_change(previous_revision)

    def record_canvas_motion(event):
        if not input_session.active or SOURCE_SHARED_POINTER not in input_session.enabled_sources:
            return
        if not shared_pointer_is_inside_canvas(event.x, event.y):
            cancel_canvas_shared_pointer()
            return
        previous_revision = input_session.pointer_revision
        input_session.record_shared_pointer(event.x, event.y)
        sync_pointer_change(previous_revision)

    if embedded_mode == "Teach":
        if sys.platform == "win32":
            input_session.pointer_bridge = Win32CanvasPointerBridge(
                receive_supplement_pointer, canvas_has_focus,
                lambda: input_session.enabled_sources,
            )
        elif sys.platform.startswith("linux"):
            from shadowplayer_worker.devices.linux_inputs import LinuxCanvasPointerBridge
            from shadowplayer_worker.devices.linux_xi2 import LinuxXI2CanvasApi

            input_session.pointer_bridge = LinuxCanvasPointerBridge(
                receive_supplement_pointer, canvas_has_focus,
                lambda: input_session.enabled_sources,
                api=LinuxXI2CanvasApi(expected_root_xid=root.winfo_id()),
            )

    def open_input_settings():
        nonlocal input_diagnostic
        if embedded_mode != "Teach" or input_diagnostic is not None:
            return
        from shadowplayer_worker.app.joystick_check_ui import JoystickCheckPanel

        stop("Teach paused while input settings are open.")
        diagnostic_generation = capture_worker.generation
        dialog = tk.Toplevel(root)
        dialog.title(training_text("Teach input devices · this session only"))
        width, height, left, top = _input_settings_window_bounds(
            dialog.winfo_screenwidth(), dialog.winfo_screenheight(),
        )
        dialog.geometry(f"{width}x{height}+{left}+{top}")
        dialog.minsize(min(width, 760), min(height, 480))
        dialog.transient(root)
        dialog.grab_set()
        content = ttk.Frame(dialog, padding=14)
        content.pack(fill="both", expand=True)
        footer = ttk.Frame(content)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        scroll_area = ttk.Frame(content)
        scroll_area.pack(fill="both", expand=True)
        scroll_area.rowconfigure(0, weight=1)
        scroll_area.columnconfigure(0, weight=1)
        settings_canvas = tk.Canvas(scroll_area, bg=training_palette()["panel"], highlightthickness=0, takefocus=False)
        settings_canvas.grid(row=0, column=0, sticky="nsew")
        vertical_scrollbar = ttk.Scrollbar(
            scroll_area, orient="vertical",
            command=lambda *args: settings_canvas.yview(*_input_settings_vertical_scroll_args(*args)),
        )
        vertical_scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal_scrollbar = ttk.Scrollbar(
            scroll_area, orient="horizontal", command=settings_canvas.xview,
        )
        horizontal_scrollbar.grid(row=1, column=0, sticky="ew")
        settings_canvas.configure(
            yscrollcommand=vertical_scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set,
        )
        settings_body = ttk.Frame(settings_canvas)
        settings_canvas.create_window((0, 0), window=settings_body, anchor="nw")

        def update_settings_scroll_region(_event=None):
            bounds = settings_canvas.bbox("all")
            if bounds is not None:
                settings_canvas.configure(scrollregion=bounds)

        settings_body.bind("<Configure>", update_settings_scroll_region, add="+")

        def keep_focused_input_visible(event):
            try:
                widget = event.widget
                canvas_width = settings_canvas.winfo_width()
                canvas_height = settings_canvas.winfo_height()
                bounds = settings_canvas.bbox("all")
                if bounds is None or canvas_width <= 1 or canvas_height <= 1:
                    return
                region_width = max(1, bounds[2] - bounds[0])
                region_height = max(1, bounds[3] - bounds[1])
                item_left = settings_canvas.canvasx(
                    widget.winfo_rootx() - settings_canvas.winfo_rootx(),
                )
                item_top = settings_canvas.canvasy(
                    widget.winfo_rooty() - settings_canvas.winfo_rooty(),
                )
                item_right = item_left + max(1, widget.winfo_width())
                item_bottom = item_top + max(1, widget.winfo_height())
                visible_left = settings_canvas.canvasx(0)
                visible_top = settings_canvas.canvasy(0)
                visible_right = settings_canvas.canvasx(canvas_width)
                visible_bottom = settings_canvas.canvasy(canvas_height)
                if item_left < visible_left:
                    settings_canvas.xview_moveto(max(0.0, (item_left - bounds[0]) / region_width))
                elif item_right > visible_right:
                    target = item_right - canvas_width
                    settings_canvas.xview_moveto(max(0.0, (target - bounds[0]) / region_width))
                if item_top < visible_top:
                    settings_canvas.yview_moveto(max(0.0, (item_top - bounds[1]) / region_height))
                elif item_bottom > visible_bottom:
                    target = item_bottom - canvas_height
                    settings_canvas.yview_moveto(max(0.0, (target - bounds[1]) / region_height))
            except (tk.TclError, AttributeError, TypeError, ValueError):
                return

        def bind_settings_focus(widget):
            widget.bind("<FocusIn>", keep_focused_input_visible, add="+")
            return widget

        def settings_label(parent, source, *, wrap=False):
            label = ttk.Label(parent, text=source, justify="left", **({"wraplength": 1} if wrap else {}))
            bind_training_text(label, source)
            if wrap:
                bind_training_wrap(label, settings_canvas, inset=48)
            return label

        settings_label(settings_body, "During Teach, selected inputs are read only while its Signal Catch canvas has focus.", wrap=True).pack(fill="x", anchor="w", pady=(0, 8))
        settings_label(settings_body, "Settings stay in memory for this app session. Device names and identifiers are not stored.", wrap=True).pack(fill="x", anchor="w", pady=(0, 10))

        source_frame = ttk.LabelFrame(settings_body, text="Input sources", padding=8)
        bind_training_text(source_frame, "Input sources")
        source_frame.pack(fill="x", pady=(0, 10))
        source_vars = {}
        source_controls = []
        for source in SUPPORTED_SOURCES:
            variable = tk.BooleanVar(master=dialog, value=source in input_session.enabled_sources)
            source_vars[source] = variable
            source_control = ttk.Checkbutton(source_frame, text=source, variable=variable)
            bind_training_text(source_control, source)
            source_controls.append(bind_settings_focus(source_control))
        # OpenAI-Codex_SourceCode01: Keep the Windows-specific pointer note on Windows.
        pointer_note = "Touchpad cursor movement may be indistinguishable from a mouse."
        if sys.platform == "win32":
            pointer_note += " Windows 11 PT_TOUCHPAD support is used only if available."
        source_note = settings_label(source_frame, pointer_note, wrap=True)

        def place_source_note(columns):
            source_note.grid(row=(len(source_controls) + columns - 1) // columns, column=0,
                             columnspan=columns, sticky="ew", padx=6, pady=(7, 0))

        bind_training_columns(settings_canvas, source_controls, inset=64, on_layout=place_source_note)
        mapping_title = "Joystick slot and control mapping"
        mapping_frame = ttk.LabelFrame(settings_body, text=mapping_title, padding=8)
        bind_training_text(mapping_frame, mapping_title)
        settings_label(mapping_frame, "Each row maps one selected joystick slot to horizontal practice control. Calibrate min/center/max, dead zone, inversion, buttons and POV. For accelerator, brake, clutch or other one-way pedals, select Unipolar and choose whether rest is at min or max.", wrap=True).pack(fill="x", anchor="w", pady=(0, 8))
        settings_label(mapping_frame, JOYSTICK_AXIS_GUIDANCE, wrap=True).pack(
            fill="x", anchor="w", pady=(0, 8),
        )
        table = ttk.Frame(mapping_frame)
        table.pack(anchor="w")
        headings = ("Source", "Slot", "Axis", "Min", "Center", "Max", "Dead zone", "Invert", "Left button", "Right button", "Unipolar", "Zero at max", "POV")
        widths = (20, 6, 7, 8, 8, 8, 9, 7, 11, 12, 8, 11, 6)
        for column, heading in enumerate(headings):
            settings_label(table, heading).grid(row=0, column=column, sticky="w", padx=2, pady=(0, 4))
        binding_vars = {}

        # OpenAI-Codex_SourceCode02: Numeric mappings use the same focus scrolling as selectors.
        def entry(parent, variable, width=7):
            return bind_settings_focus(ttk.Entry(parent, textvariable=variable, width=width))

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
            settings_label(table, source).grid(row=row, column=0, sticky="w", padx=2, pady=2)
            slot_control = ttk.Spinbox(table, from_=0, to=15,
                                       textvariable=values["slot"], width=widths[1])
            slot_control.grid(row=row, column=1, padx=2)
            bind_settings_focus(slot_control)
            axis_control = ttk.Combobox(
                table, values=("None", *JOYSTICK_AXES), state="readonly",
                textvariable=values["axis"], width=widths[2] - 1,
            )
            axis_control.grid(row=row, column=2, padx=2)
            bind_settings_focus(axis_control)
            for column, name in enumerate(("minimum", "center", "maximum"), 3):
                entry(table, values[name], widths[column] - 1).grid(row=row, column=column, padx=2)
            entry(table, values["deadzone"], widths[6] - 1).grid(row=row, column=6, padx=2)
            inverted_control = ttk.Checkbutton(table, variable=values["inverted"])
            inverted_control.grid(row=row, column=7, padx=2)
            bind_settings_focus(inverted_control)
            entry(table, values["left"], widths[8] - 1).grid(row=row, column=8, padx=2)
            entry(table, values["right"], widths[9] - 1).grid(row=row, column=9, padx=2)
            unipolar_control = ttk.Checkbutton(table, variable=values["unipolar"])
            unipolar_control.grid(row=row, column=10, padx=2)
            bind_settings_focus(unipolar_control)
            zero_at_max_control = ttk.Checkbutton(table, variable=values["zero_at_max"])
            zero_at_max_control.grid(row=row, column=11, padx=2)
            bind_settings_focus(zero_at_max_control)
            pov_control = ttk.Checkbutton(table, variable=values["pov"])
            pov_control.grid(row=row, column=12, padx=2)
            bind_settings_focus(pov_control)



        def parse_button(value):
            value = value.get().strip().lower()
            if value in ("", "off", "none"):
                return None
            result = int(value)
            if not 0 <= result < 32:
                raise ValueError("Button mappings must be off or 0–31")
            return result

        def selected_sources():
            return {source for source, variable in source_vars.items() if variable.get()}

        def read_binding(source):
            values = binding_vars[source]
            calibration = AxisCalibration(
                int(values["minimum"].get()), int(values["center"].get()),
                int(values["maximum"].get()), float(values["deadzone"].get()),
                bool(values["inverted"].get()), bool(values["unipolar"].get()),
                bool(values["zero_at_max"].get()),
            )
            axis = values["axis"].get()
            return JoystickBinding(
                source=source, slot=int(values["slot"].get()), axis=None if axis == "None" else axis,
                calibration=calibration,
                left_button=parse_button(values["left"]),
                right_button=parse_button(values["right"]),
                use_pov=bool(values["pov"].get()),
            )

        def diagnostic_is_current():
            return (input_diagnostic is diagnostic and surface.winfo_viewable()
                    and capture_worker.generation == diagnostic_generation
                    and game is None and supplement_round is None and not input_session.active)

        diagnostic_area = ttk.Frame(settings_body, height=1)
        diagnostic_area.pack(fill="x", pady=(0, 8))
        diagnostic = JoystickCheckPanel(
            diagnostic_area, dialog=dialog, viewport=settings_canvas, selected_sources=selected_sources,
            read_binding=read_binding, is_current=diagnostic_is_current, on_focus=bind_settings_focus,
        )
        input_diagnostic = diagnostic
        diagnostic.watch(source_vars.values(), sources=True)
        diagnostic.watch(variable for values in binding_vars.values() for variable in values.values())
        mapping_frame.pack(fill="x", pady=(0, 2))

        def apply_settings():
            diagnostic.stop()
            try:
                selected = selected_sources()
                if not selected:
                    raise ValueError("Select at least one input source before applying Teach settings")
                bindings = {source: read_binding(source) for source in binding_vars}
                input_session.configure(selected, bindings)
                input_status.set(
                    "Saved in memory only. Start Teach to enable selected sources; reads stop when its canvas loses focus."
                    if selected - {SOURCE_KEYBOARD} else
                    "Keyboard only. Additional device inputs are off."
                )
                dialog.destroy()
            except (ValueError, TypeError, tk.TclError) as error:
                messagebox.showerror(training_text("Invalid input mapping"), str(error), parent=dialog)

        def cancel_settings():
            diagnostic.stop(render=False)
            dialog.destroy()

        def escape_settings(_event):
            if diagnostic.active:
                diagnostic.stop()
            else:
                cancel_settings()
            return "break"

        def settings_destroyed(event):
            nonlocal input_diagnostic
            if event.widget is dialog and input_diagnostic is diagnostic:
                input_diagnostic = None

        button_row = ttk.Frame(footer)
        button_row.pack(side="bottom", anchor="e", fill="x")
        apply_button = ttk.Button(button_row, text="Apply", command=apply_settings)
        cancel_button = ttk.Button(button_row, text="Cancel", command=cancel_settings, default="active")
        bind_training_text(apply_button, "Apply")
        bind_training_text(cancel_button, "Cancel")
        bind_training_columns(dialog, (apply_button, cancel_button), maximum=2, inset=48)
        input_status_label = ttk.Label(footer, wraplength=1, justify="left")
        bind_training_variable(input_status_label, input_status, renderer=_teach_input_status_text)
        input_status_label.pack(fill="x", anchor="w")
        bind_training_wrap(input_status_label, dialog, inset=48)
        bind_training_scroll(settings_canvas, settings_body)
        dialog.bind("<Escape>", escape_settings, add="+")
        dialog.bind("<Destroy>", settings_destroyed, add="+")
        dialog.protocol("WM_DELETE_WINDOW", cancel_settings)
        cancel_button.focus_set()

    def publish_quality(summary, *, sampling=None):
        if embedded_mode != "Imitation":
            policy.teach_quality = summary
        quality_status.set(
            format_teach_sampling_status(*sampling) if sampling is not None
            else format_quality_summary(summary)
        )
        if embedded_mode != "Imitation" and quality_changed is not None:
            quality_changed(summary)

    # OpenAI-Codex_SourceCode04: expose local round state to the shell's Skip control.
    def get_round_active():
        return game is not None or supplement_round is not None

    def notify_activity_changed():
        nonlocal notifying_activity
        if notifying_activity or not callable(on_activity_changed):
            return
        notifying_activity = True
        try:
            # This synchronous observer only refreshes the shell's Skip state.
            on_activity_changed()
        except Exception:
            pass
        finally:
            notifying_activity = False

    def stop(reason, *, teach_round_completed=False, supplement_reason=None,
             notify_round_stopped=True, input_status_detail=None):
        nonlocal game, pending, session, capture_requested_at, latest_device_control, last_device_poll_at
        if notifying_activity:
            return False
        if input_diagnostic is not None and input_diagnostic.active:
            input_diagnostic.stop()
        stopped_game = game
        # OpenAI-Codex_SourceCode04: keep the previous model until a Teach label has been applied.
        teach_game = (
            stopped_game if getattr(stopped_game, "mode", None) == "Teach"
            and teach_handoff.sample_sources else None
        )
        teach_policy = policy
        finishing_supplement = supplement_round
        supplement_outcome = None
        if finishing_supplement is not None:
            outcome_reason = supplement_reason or _supplement_stop_reason(reason)
            summary = input_timeline.quality_summary
            if summary.get("observations") != len(finishing_supplement.rows):
                summary = ()
            try:
                supplement_outcome = finishing_supplement.outcome(
                    outcome_reason, summary,
                )
            except (ImportError, TypeError, ValueError, RuntimeError) as error:
                print(f"Signal Catch supplement outcome rejected: {error}", file=sys.stderr)
                outcome_reason = "invalid"
                supplement_outcome = finishing_supplement.outcome(outcome_reason)
        try:
            teach_source = input_source_category(input_session.enabled_sources)
        except Exception:
            teach_source = "unknown"

        def finish_stop():
            nonlocal game, pending, session, capture_requested_at, supplement_round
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
            keyboard_keys.clear()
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
                if finishing_supplement is None:
                    if stopped_game is not None and (stopped_game.mode != "Teach" or teach_game is not None):
                        reset_policy = getattr(policy, "reset", None)
                        if callable(reset_policy):
                            reset_policy()
            except Exception as error:
                print(f"Signal Catch transient state cleanup failed: {error}", file=sys.stderr)
            if finishing_supplement is not None:
                finishing_supplement.clear()
                if supplement_round is finishing_supplement:
                    supplement_round = None
            if embedded_mode == "Teach":
                try:
                    input_status.set(
                        input_status_detail
                        or "Inputs released. Selected sources are idle until a focused Teach round starts."
                    )
                except tk.TclError:
                    pass
            if game is not None or finishing_supplement is not None:
                try:
                    status.set(reason)
                except tk.TclError:
                    pass
            game = None

        notify = (
            (lambda: supplement_finished(supplement_outcome))
            if finishing_supplement is not None and callable(supplement_finished)
            else lambda: teach_handoff.publish(
                teach_game, teach_policy, demonstration_changed, teach_source,
                completed=bool(teach_round_completed),
            )
        )
        notification_ok = _cleanup_then_notify(finish_stop, notify)
        teach_handoff.clear_observations()
        if (notify_round_stopped and embedded_mode == "Imitation"
                and callable(round_stopped)):
            try:
                round_stopped(reason)
            except Exception:
                try:
                    status.set(
                        "The temporary source policy could not be cleared safely. "
                        "The Imitate controller must be reopened before another round."
                    )
                except tk.TclError:
                    pass
        if not notification_ok:
            try:
                if finishing_supplement is not None:
                    status.set(f"{reason} The supplement result callback failed; the active model was kept.")
                else:
                    status.set(
                        f"{reason} Recorded Teach rows remain in memory, but the review list could not refresh. "
                        "The notification did not change the in-memory policy."
                    )
            except tk.TclError:
                pass
        if stopped_game is not None or finishing_supplement is not None:
            notify_activity_changed()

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
        teach_step_label = None
        teach_step_control = None
        if game is None or root.focus_get() is not canvas:
            stop("Paused on focus loss. Start a new round.", supplement_reason="focus")
            return
        if ((supplement_round is not None and supplement_round.full)
                or (game.mode == "Teach" and supplement_round is None and teach_handoff.full)):
            stop("Teach reached its observation capacity.", supplement_reason="capacity")
            return
        action = int("Right" in keys) - int("Left" in keys)
        teach_control = None
        if embedded_mode == "Teach" and game.mode == "Teach":
            if not input_session.enabled_sources:
                stop("Teach stopped because no input source is selected; no neutral action was recorded.",
                     supplement_reason="unavailable")
                return
            try:
                poll_at = time.monotonic()
                polled = False
                if not input_session.active or poll_at - last_device_poll_at >= 0.02:
                    latest_device_control = input_session.poll(
                        focused=True, canvas_handle=canvas.winfo_id(),
                        paddle_x=game.x, canvas_width=WIDTH,
                    )
                    last_device_poll_at = time.monotonic()
                    polled = True
                if input_session.selected_sources_are_unavailable:
                    stop(
                        "Teach stopped because every selected input source is unavailable; no neutral action was recorded.",
                        supplement_reason="unavailable",
                        input_status_detail=_teach_input_status_source(input_session.status),
                    )
                    return
                teach_control, source_snapshot, active_source_snapshot = current_teach_state()
                sync_at = last_device_poll_at if polled else time.monotonic()
                sync_teach_input(
                    teach_control, sync_at, source_snapshot, active_source_snapshot,
                )
                if latest_device_control is not None and input_session.status:
                    input_status.set(_teach_input_status_source(input_session.status))
            except Exception as error:
                stop("Teach stopped after invalid input-device data.",
                     supplement_reason="invalid")
                print(f"Signal Catch device input stopped: {error}", file=sys.stderr)
                return
        if game.mode != "Human":
            try:
                if session is None or not session.active:
                    raise RuntimeError("Canvas observation is not active")
                if (sys.platform != "win32"
                        and not (sys.platform.startswith("linux") and callable(canvas_capture))):
                    raise RuntimeError("The current platform has no verified canvas capture adapter")
                result = capture_worker.poll()
                now = time.monotonic()
                if capture_requested_at is None:
                    capture_requested_at = now
                    expected_size = (
                        (canvas.winfo_width(), canvas.winfo_height())
                        if canvas_capture is not None else None
                    )
                    if not capture_worker.request(canvas.winfo_id(), expected_size):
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
                    observed_at = time.monotonic()
                    if not _capture_timestamp_is_valid(
                            requested_at, captured_at, observed_at):
                        raise ValueError("Canvas capture timestamp is outside its request interval")
                    if frame is None or captured_at - requested_at > MAX_FRAME_GAP:
                        raise TimeoutError("Canvas frame expired before analysis")
                    if observed_at - captured_at > MAX_FRAME_GAP:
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
                    aligned_inputs = (
                        timed_controls.at_snapshot(observation.captured_at)
                        if embedded_mode == "Teach" else None
                    )
                    if embedded_mode == "Teach":
                        aligned_control, aligned_sources, aligned_active = (
                            aligned_inputs if aligned_inputs is not None
                            else (None, frozenset(), frozenset())
                        )
                        directions, present, start_directions, overlap = timed_controls.teach_evidence_between(
                            input_timeline.last_sample_at, observation.captured_at,
                        )
                    else:
                        aligned_control = None
                        aligned_sources = frozenset((SOURCE_KEYBOARD,))
                        aligned_active = frozenset()
                        directions, present, start_directions, overlap = 0, False, 0, False
                    continuous_control = (
                        aligned_control
                        if embedded_mode == "Teach"
                        and bool(input_session.enabled_sources - {SOURCE_KEYBOARD})
                        else None
                    )
                    aligned = input_timeline.sample(
                        observation.captured_at, observation.dx, observation.dy,
                        control=(None if supplement_round is not None else continuous_control),
                    )
                    label = _teach_sample_label(
                        aligned, aligned_control, aligned_sources, aligned_active,
                        directions, present, start_directions, overlap,
                    )
                    teach_step_label = label
                    teach_step_control = aligned_control
            except UnsupportedImitationAction as error:
                stop(str(error))
                return
            except Exception as error:
                stop("Observation stopped. Start a new round.", supplement_reason="capture")
                print(f"Visual session stopped: {error}", file=sys.stderr)
                return
        now = time.monotonic()
        elapsed = now - previous
        if not 0 < elapsed <= MAX_FRAME_GAP:
            stop("Frame expired or delayed over 100 ms. Start a new round.",
                 supplement_reason="capture")
            return
        try:
            if game.mode == "Teach":
                _advance_teach_step(game, teach_step_label, teach_step_control, elapsed)
                # The deadline and the game step must succeed before committing a label.
                if supplement_round is not None:
                    if teach_step_label is None:
                        supplement_round.omit_observation()
                    else:
                        label_action, source_category = teach_step_label
                        supplement_round.append(
                            observation.captured_at, observation.dx, observation.dy,
                            label_action, source_category,
                        )
                    quality_status.set(format_teach_sampling_status(
                        input_timeline.sample_count, len(supplement_round.rows),
                        supplement_round.omitted_count,
                    ))
                else:
                    if teach_step_label is None:
                        teach_handoff.observe(None)
                    else:
                        replacing = not teach_handoff.sample_sources
                        if replacing:
                            policy.clear()
                        label_action, source_category = teach_step_label
                        policy.record(
                            observation.captured_at, observation.dx, observation.dy,
                            label_action,
                        )
                        teach_handoff.observe(source_category)
                        if replacing and policy_changed is not None:
                            policy_changed(policy, "teach_reset")
                    counts = teach_handoff.counts
                    if teach_handoff.sample_sources:
                        summary = input_timeline.quality_summary if not counts[2] else None
                        publish_quality(summary, sampling=counts)
                    else:
                        quality_status.set(format_teach_sampling_status(*counts))
            else:
                game.advance(action, elapsed)
        except Exception as error:
            stop("Round stopped after an invalid update.", supplement_reason="invalid")
            print(f"Signal Catch stopped: {error}", file=sys.stderr)
            return
        previous = now
        if game.drops == len(COURSE):
            if supplement_round is not None:
                stop("Supplement round complete.", supplement_reason="complete")
                return
            scores[game.mode] = (f"{game.catches}/{game.drops}  •  {game.travel_px:.0f} px"
                                 f"  •  {game.reversals} turns  •  {game.seconds:.1f} s")
            if game.mode == "Teach" and teach_handoff.sample_sources:
                trained = False
                try:
                    trained = policy.train()
                except Exception as error:
                    print(f"Signal Catch Teach training failed: {error}", file=sys.stderr)
                if policy_changed is not None:
                    try:
                        policy_changed(policy, "teach_trained" if trained else "teach_untrained")
                    except Exception as error:
                        print(f"Signal Catch Teach state update failed: {error}", file=sys.stderr)
            try:
                results.set("\n".join(f"{m}    {scores.get(m, 'No completed round')}" for m in ("Human", "Teach", "Visual", "Imitation")))
                print(json.dumps(asdict(game)), flush=True)
            except Exception as error:
                print(f"Signal Catch result display failed: {error}", file=sys.stderr)
            completion = "Round complete. The score shows catches for this round."
            if game.mode == "Teach":
                if teach_handoff.sample_sources:
                    if trained:
                        completion += " PlayStyle is ready. Open Imitate to try it."
                    elif embedded_mode == "Teach":
                        completion = embedded_untrained_teach_summary(policy)
                        if not callable(supplement_finished) and policy.sample_count < policy.CAPACITY:
                            completion = completion.rsplit("\n", 1)[0]
                    else:
                        completion += " PlayStyle is not ready. " + imitation_policy_description(policy)
                else:
                    completion += " No validated demonstration was recorded. The current model was kept."
            stop(completion,
                 teach_round_completed=game.mode == "Teach")
            return
        draw()
        pending = root.after(25, tick)

    # OpenAI-Codex_SourceCode01: hand off the canvas with a guard tied to this round.
    def notify_teach_round_started(is_current):
        if embedded_mode == "Teach" and callable(on_teach_round_started):
            on_teach_round_started(canvas, is_current)

    def start(mode):
        nonlocal game, previous, pending, session, latest_device_control, last_device_poll_at
        if notifying_activity or input_diagnostic is not None:
            return False
        if supplement_round is not None:
            status.set("Stop the active supplement before starting another play mode.")
            return False
        if mode == "Teach" and not input_session.enabled_sources:
            status.set("Select at least one input source before starting Teach. No samples were changed.")
            return
        stop("Stopped", notify_round_stopped=False)
        # Import capture dependencies before starting the frame deadline.
        if mode != "Human":
            try:
                from PIL import ImageChops
                if sys.platform == "win32":
                    from PIL import ImageGrab
                elif not (sys.platform.startswith("linux") and callable(canvas_capture)):
                    raise ImportError("A verified Linux canvas capture adapter is required")
            except ImportError:
                status.set("Visual modes require a verified capture adapter for this platform.")
                return
        if mode == "Imitation" and not policy.ready:
            status.set(imitation_policy_description(policy))
            return
        if mode == "Teach" and policy.sample_count:
            if policy.ready:
                replacement_prompt = (
                    "When this Teach round records its first sample, it will replace the current "
                    "{0} in-memory samples and model. Export the learning ZIP first if you want to keep them."
                )
            else:
                replacement_prompt = (
                    "When this Teach round records its first sample, it will replace all {0} in-memory samples. "
                    "You cannot export this untrained model as a learning ZIP. Cancel to keep your samples."
                )
            if not messagebox.askokcancel(
                "Replace Signal Catch demonstration" if standalone else training_text("Replace Signal Catch demonstration"),
                (replacement_prompt if standalone else training_text(replacement_prompt)).format(policy.sample_count),
                parent=root, default="cancel",
            ):
                status.set("Teach round cancelled. The current demonstration and model were kept.")
                return
        canvas.focus_set()
        game = Round(mode)
        try:
            if mode == "Teach":
                teach_handoff.begin_round()
            if mode != "Human":
                session = SignalCatchSession()
                session.activate()
            if mode == "Teach":
                latest_device_control = None
                last_device_poll_at = 0.0
                keyboard_keys.clear()
                timed_controls.clear()
                initial_control, initial_sources, initial_active = current_teach_state()
                sync_teach_input(initial_control, time.monotonic(), initial_sources, initial_active)
                input_timeline.activate()
                quality_status.set(format_teach_sampling_status(0, 0, 0))
            draw()
            previous = time.monotonic()
            pending = root.after(35, tick)
        except Exception:
            stop("Stopped")
            raise
        notify_activity_changed()
        if mode == "Teach":
            notify_teach_round_started(lambda started=game: game is started)

    def begin_supplement_capture():
        nonlocal game, previous, pending, session
        if supplement_round is None:
            return False
        keys.clear()
        keyboard_keys.clear()
        input_timeline.clear()
        timed_controls.clear()
        game = Round("Teach")
        session = SignalCatchSession()
        session.activate()
        input_timeline.activate()
        initial_control, initial_sources, initial_active = current_teach_state()
        if not initial_sources:
            game = None
            session.clear()
            session = None
            input_timeline.clear()
            return False
        started_at = time.monotonic()
        sync_teach_input(initial_control, started_at, initial_sources, initial_active)
        draw()
        previous = started_at
        pending = root.after(35, tick)
        return True

    def await_supplement_source():
        nonlocal pending, latest_device_control, last_device_poll_at
        pending = None
        if supplement_round is None:
            return
        if not canvas_has_focus():
            stop("Supplement stopped after canvas focus was lost.",
                 supplement_reason="focus")
            return
        if not input_session.enabled_sources:
            stop("Supplement stopped because no input source is selected.",
                 supplement_reason="unavailable")
            return
        try:
            latest_device_control = input_session.poll(
                focused=True, canvas_handle=canvas.winfo_id(),
                paddle_x=240, canvas_width=WIDTH,
            )
            last_device_poll_at = time.monotonic()
            detail = _teach_input_status_source(input_session.status)
            if input_session.selected_sources_are_unavailable:
                stop(
                    "Supplement input sources are unavailable.",
                    supplement_reason="unavailable",
                    input_status_detail=detail,
                )
                return
            if detail is not None:
                input_status.set(detail)
            _control, available_sources, _active = current_teach_state()
            if not available_sources:
                status.set(
                    "Waiting for selected pointer input. Move the mouse on this canvas or keep a touch/pen contact active until capture begins; no frame is being captured."
                )
                pending = root.after(25, await_supplement_source)
                return
            if not begin_supplement_capture():
                stop("Supplement input source is unavailable.",
                     supplement_reason="unavailable")
        except Exception as error:
            stop("Supplement stopped after invalid input-device data.",
                 supplement_reason="invalid")
            print(f"Signal Catch supplement wait failed: {error}", file=sys.stderr)

    def start_supplement_round(round_id, base_revision):
        nonlocal pending, latest_device_control, last_device_poll_at, supplement_round
        if notifying_activity:
            return False
        if controller is not None:
            try:
                controller._require_policy_controller_usable()
            except RuntimeError:
                return False
        if (embedded_mode != "Teach" or not callable(supplement_finished)
                or game is not None or pending is not None or supplement_round is not None):
            return False
        try:
            candidate = _SupplementRound(round_id, base_revision)
        except (TypeError, ValueError):
            return False
        if not input_session.enabled_sources:
            status.set("Select an available input source before starting the supplement.")
            return False
        if (sys.platform != "win32"
                and not (sys.platform.startswith("linux") and callable(canvas_capture))):
            status.set("The Signal Catch supplement requires a verified canvas capture adapter.")
            return False
        try:
            from PIL import ImageChops
            if sys.platform == "win32":
                from PIL import ImageGrab
        except ImportError:
            status.set("Visual modes require Pillow with canvas capture.")
            return False

        try:
            canvas.focus_set()
            if not canvas_has_focus():
                status.set("Focus the Signal Catch canvas before starting a supplement.")
                return False
            capture_worker.invalidate()
            if capture_worker.busy:
                status.set("The previous canvas capture has not returned.")
                return False
            input_session.stop()
            latest_device_control = input_session.poll(
                focused=True, canvas_handle=canvas.winfo_id(),
                paddle_x=240, canvas_width=WIDTH,
            )
            last_device_poll_at = time.monotonic()
            if input_session.selected_sources_are_unavailable:
                detail = _teach_input_status_source(input_session.status)
                input_session.stop()
                if detail is not None:
                    input_status.set(detail)
                status.set("No selected input source is currently available.")
                return False
            candidate.outcome("stop")
        except Exception as error:
            try:
                input_session.stop()
            except Exception:
                pass
            status.set("The supplement could not start because its inputs or capture setup are unavailable.")
            print(f"Signal Catch supplement start failed: {error}", file=sys.stderr)
            return False

        supplement_round = candidate
        try:
            _control, available_sources, _active = current_teach_state()
            started = begin_supplement_capture() if available_sources else False
        except Exception as error:
            stop("Supplement stopped after invalid capture setup.",
                 supplement_reason="invalid")
            print(f"Signal Catch supplement start failed: {error}", file=sys.stderr)
            return True
        if available_sources and not started:
            stop("Supplement input source is unavailable.",
                 supplement_reason="unavailable")
            return True
        if not available_sources:
            try:
                status.set(
                    "Waiting for selected pointer input. Move the mouse on this canvas or keep a touch/pen contact active until capture begins; no frame is being captured."
                )
                pending = root.after(25, await_supplement_source)
            except Exception as error:
                supplement_round.clear()
                supplement_round = None
                input_session.stop()
                notify_activity_changed()
                status.set("The supplement could not wait for an input source.")
                print(f"Signal Catch supplement wait could not start: {error}", file=sys.stderr)
                return False
        notify_activity_changed()
        notify_teach_round_started(lambda: supplement_round is candidate)
        return True

    def close():
        try:
            stop("Window closed", supplement_reason="close")
        finally:
            try:
                capture_worker.close()
            finally:
                if standalone:
                    root.destroy()

    def transfer(export):
        nonlocal policy
        from tkinter import filedialog, messagebox
        from pathlib import Path
        from zipfile import BadZipFile

        from shadowplayer_worker.learning.learning_package import (
            load_package, prepare_package_preview, save_package_preview,
        )
        from shadowplayer_worker.app.scope_preview import format_package_preview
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
        selected_label = "Start Teach" if embedded_mode == "Teach" else "Start Imitate"
        embedded_start_button = page_button(controls, selected_label, start_embedded_play, primary=True)
        page_controls = [
            embedded_start_button,
            page_button(controls, "Stop and clear session", lambda: controller.stop()),
        ]
        if embedded_mode == "Teach":
            page_controls.append(page_button(controls, "Input device settings…", open_input_settings))
        bind_training_columns(surface, page_controls, maximum=2, inset=48)
        page_label(surface, text="Round scores show catches. Local model readiness is shown above.",
                   colour="muted", wrap=True).pack(fill="x", anchor="w", pady=(0, 4))
        page_label(surface, textvariable=results, colour="accent", renderer=training_score_text).pack(anchor="w", pady=8)
        if embedded_mode == "Teach":
            page_label(
                surface, textvariable=input_status, colour="accent", wrap=True,
                renderer=_teach_input_status_text,
            ).pack(fill="x", anchor="w", pady=(0, 4))
            page_label(surface, textvariable=quality_status, colour="accent", wrap=True).pack(
                fill="x", anchor="w", pady=(0, 4),
            )

    def refresh_embedded_start_button():
        if embedded_start_button is not None:
            usable = controller is None or not controller._policy_transaction_failed
            enabled = usable and (policy.ready or embedded_mode == "Teach")
            embedded_start_button.configure(state="normal" if enabled else "disabled")
        if guidance_status is not None:
            guidance_status.set(
                embedded_learning_guide(embedded_mode) if embedded_mode == "Teach"
                else imitation_policy_description(policy) + "\n" + embedded_learning_guide(embedded_mode)
            )

    def replace_policy(candidate):
        nonlocal policy
        if supplement_round is not None:
            return False
        stop("Loaded learning data; no round is running.")
        policy = candidate
        publish_quality(getattr(policy, "teach_quality", None))
        scores.clear()
        results.set("")
        refresh_embedded_start_button()
        return policy

    def record_supplement_key(key, pressed, timestamp):
        if supplement_round is None or not input_session.keyboard_enabled:
            return
        if pressed == (key in keyboard_keys):
            return
        input_timeline.record_key(key, pressed, timestamp)
        if pressed:
            keyboard_keys.add(key)
        else:
            keyboard_keys.discard(key)

    def key_down(event):
        if event.keysym not in ("Left", "Right"):
            return
        keys.add(event.keysym)
        event_at = time.monotonic()
        if game is not None and game.mode == "Teach":
            try:
                record_supplement_key(event.keysym, True, event_at)
                if supplement_round is None and (embedded_mode != "Teach" or input_session.keyboard_enabled):
                    input_timeline.record_key(event.keysym, True, event_at)
                if embedded_mode == "Teach":
                    sync_teach_input(current_teach_control(), event_at)
            except OverflowError as error:
                stop("Supplement input event capacity reached.",
                     supplement_reason="capacity")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)
            except ValueError as error:
                stop("Teaching stopped after an invalid input event.",
                     supplement_reason="invalid")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)

    def key_up(event):
        if event.keysym not in ("Left", "Right"):
            return
        keys.discard(event.keysym)
        event_at = time.monotonic()
        if game is not None and game.mode == "Teach":
            try:
                record_supplement_key(event.keysym, False, event_at)
                if supplement_round is None and (embedded_mode != "Teach" or input_session.keyboard_enabled):
                    input_timeline.record_key(event.keysym, False, event_at)
                if embedded_mode == "Teach":
                    sync_teach_input(current_teach_control(), event_at)
            except OverflowError as error:
                stop("Supplement input event capacity reached.",
                     supplement_reason="capacity")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)
            except ValueError as error:
                stop("Teaching stopped after an invalid input event.",
                     supplement_reason="invalid")
                print(f"Signal Catch input recording stopped: {error}", file=sys.stderr)

    canvas.bind("<KeyPress>", key_down)
    canvas.bind("<KeyRelease>", key_up)
    if embedded_mode == "Teach":
        canvas.bind("<Motion>", record_canvas_motion)
        canvas.bind("<Leave>", cancel_canvas_shared_pointer)
    def close_canvas_capture(event):
        if event.widget is canvas:
            capture_worker.close()

    canvas.bind("<Destroy>", close_canvas_capture, add="+")
    canvas.bind("<FocusOut>", lambda _: stop(
        "Focus lost. Start a new round.", supplement_reason="focus",
    ))
    if not standalone:
        bind_training_canvas_focus(canvas, canvas_parent)
    if standalone:
        root.bind("<Escape>", lambda _: stop("Stopped"))
        root.protocol("WM_DELETE_WINDOW", close)
        root.mainloop()
        return None

    canvas.bind("<Escape>", lambda _event: (
        stop("Escape", supplement_reason="escape"), "break",
    )[1])
    surface.bind("<Escape>", lambda _event: (
        stop("Escape", supplement_reason="escape"), "break",
    )[1])
    controller = EmbeddedPlayController(
        surface, embedded_mode, policy, start, stop, replace_policy,
        refresh_embedded_start_button, start_supplement_round,
        lambda: supplement_round is not None, lambda: policy,
        get_round_active=get_round_active,
    )
    refresh_embedded_start_button()
    return controller


if __name__ == "__main__":
    main()

# Signature: OpenAI-Codex_Observed41
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_Training49
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode03
