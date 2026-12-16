"""Timestamp-aligned, in-memory keyboard demonstrations. OpenAI-Codex."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import isfinite

TEACH_QUALITY_SCHEMA = "shadowplayer-teach-quality/1"
TEACH_QUALITY_CAPACITY = 2048
TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL = 255


@dataclass(frozen=True)
class InputEvent:
    timestamp: float
    key: str
    pressed: bool


@dataclass(frozen=True)
class AlignedSample:
    timestamp: float
    dx: float
    dy: float
    action: int
    events: tuple[InputEvent, ...]
    merged_short_press_extra_taps: int = 0
    ambiguous_short_press_interval_skipped: bool = False
    control: float | None = None


def format_quality_summary(summary):
    """Format numeric Teach counters without exposing individual input events."""
    if not isinstance(summary, dict) or summary.get("schema") != TEACH_QUALITY_SCHEMA:
        return "Teach quality summary unavailable (legacy ZIP or no Teach session)."
    merged = summary["merged_short_press_intervals"]
    ambiguous = summary["ambiguous_skipped_intervals"]
    merged_unit = "interval" if merged == 1 else "intervals"
    ambiguous_unit = "interval" if ambiguous == 1 else "intervals"
    return (
        "Teach quality (retained observation rows / capture intervals): "
        f"{summary['observations']} observation rows; "
        f"{summary['direction_labels']} directional-label rows; "
        f"{merged} {merged_unit} merged repeated same-direction short presses "
        f"({summary['merged_short_press_extra_taps']} extra taps folded into one label); "
        f"{ambiguous} ambiguous opposite-direction capture {ambiguous_unit} skipped as neutral."
    )


class HumanInputTimeline:
    """Pair captured numeric observations with held keys and one-frame taps."""

    EVENT_CAPACITY = 4096
    PENDING_CAPACITY = 512
    SAMPLE_CAPACITY = TEACH_QUALITY_CAPACITY

    def __init__(self):
        self._active = False
        self._physical = set()
        self._observed = set()
        self._pending = deque()
        self._events = deque(maxlen=self.EVENT_CAPACITY)
        self._samples = deque(maxlen=self.SAMPLE_CAPACITY)
        self._last_event_at = None
        self._last_sample_at = None

    @property
    def active(self):
        return self._active

    @property
    def event_count(self):
        return len(self._events)

    @property
    def sample_count(self):
        return len(self._samples)

    @property
    def events(self):
        return tuple(self._events)

    @property
    def samples(self):
        return tuple(self._samples)

    @property
    def last_sample_at(self):
        return self._last_sample_at

    @property
    def quality_summary(self):
        """Return bounded numeric counts over retained observation rows only."""
        samples = tuple(self._samples)
        extras = sum(sample.merged_short_press_extra_taps for sample in samples)
        return {
            "schema": TEACH_QUALITY_SCHEMA,
            "observations": len(samples),
            "direction_labels": sum(
                sample.action in (-1, 1)
                or (sample.control is not None and sample.control != 0)
                for sample in samples
            ),
            "merged_short_press_intervals": sum(
                sample.merged_short_press_extra_taps > 0 for sample in samples
            ),
            "merged_short_press_extra_taps": extras,
            "ambiguous_skipped_intervals": sum(
                sample.ambiguous_short_press_interval_skipped for sample in samples
            ),
        }

    def activate(self):
        self.clear()
        self._active = True

    def clear(self):
        self._active = False
        self._physical.clear()
        self._observed.clear()
        self._pending.clear()
        self._events.clear()
        self._samples.clear()
        self._last_event_at = None
        self._last_sample_at = None

    @staticmethod
    def _time(value):
        if type(value) not in (int, float):
            raise ValueError("Expected a monotonic timestamp")
        try:
            result = float(value)
        except OverflowError as error:
            raise ValueError("Timestamp is outside numeric range") from error
        if not isfinite(result):
            raise ValueError("Expected a finite timestamp")
        return result

    def record_key(self, key: str, pressed: bool, timestamp: float) -> bool:
        if not self._active:
            raise RuntimeError("Start Teach before recording key events")
        if key not in ("Left", "Right") or type(pressed) is not bool:
            raise ValueError("Only left and right key transitions are supported")
        timestamp = self._time(timestamp)
        if self._last_event_at is not None and timestamp < self._last_event_at:
            raise ValueError("Input timestamps must be nondecreasing")
        if self._last_sample_at is not None and timestamp < self._last_sample_at:
            raise ValueError("Input event predates the latest captured observation")
        already_down = key in self._physical
        if already_down == pressed:
            return False
        if len(self._pending) >= self.PENDING_CAPACITY:
            raise ValueError("Too many key transitions between observations")
        event = InputEvent(timestamp, key, pressed)
        self._pending.append(event)
        self._events.append(event)
        self._last_event_at = timestamp
        if pressed:
            self._physical.add(key)
        else:
            self._physical.remove(key)
        return True

    def sample(self, timestamp: float, dx: float, dy: float, control=None) -> AlignedSample:
        if not self._active:
            raise RuntimeError("Start Teach before sampling observations")
        timestamp = self._time(timestamp)
        for value in (dx, dy):
            if type(value) not in (int, float):
                raise ValueError("Observation coordinates must be finite")
            try:
                numeric = float(value)
            except OverflowError as error:
                raise ValueError("Observation coordinates are outside numeric range") from error
            if not isfinite(numeric):
                raise ValueError("Observation coordinates must be finite")
        if self._last_sample_at is not None and timestamp <= self._last_sample_at:
            raise ValueError("Observation timestamps must increase")
        if control is not None:
            if type(control) not in (int, float):
                raise ValueError("Continuous control must be numeric")
            try:
                control = float(control)
            except OverflowError as error:
                raise ValueError("Continuous control is outside numeric range") from error
            if not isfinite(control) or not -1 <= control <= 1:
                raise ValueError("Continuous control must be finite and between -1 and 1")
        included = []
        new_directions = set()
        overlapping = len(self._observed) > 1
        press_since_neutral = set()
        completed_taps = {}
        while self._pending and self._pending[0].timestamp <= timestamp:
            event = self._pending.popleft()
            included.append(event)
            if event.pressed:
                if event.key not in self._observed:
                    new_directions.add(event.key)
                    press_since_neutral.add(event.key)
                self._observed.add(event.key)
                overlapping |= len(self._observed) > 1
            else:
                if event.key in self._observed:
                    if event.key in press_since_neutral:
                        completed_taps[event.key] = completed_taps.get(event.key, 0) + 1
                        press_since_neutral.discard(event.key)
                self._observed.discard(event.key)
        action = int("Right" in self._observed) - int("Left" in self._observed)
        merged_extra_taps = 0
        ambiguous_interval_skipped = False
        if overlapping or len(new_directions) > 1:
            # Opposite presses in one interval cannot establish a single label.
            action = 0
            ambiguous_interval_skipped = True
        elif not self._observed and len(completed_taps) == 1:
            key, tap_count = next(iter(completed_taps.items()))
            action = 1 if key == "Right" else -1
            merged_extra_taps = max(0, tap_count - 1)
        if control == 0 and action != 0:
            control = float(action)
        sample = AlignedSample(
            timestamp, float(dx), float(dy), action, tuple(included),
            merged_extra_taps, ambiguous_interval_skipped, control,
        )
        self._samples.append(sample)
        self._last_sample_at = timestamp
        return sample


# Signature: OpenAI-Codex
