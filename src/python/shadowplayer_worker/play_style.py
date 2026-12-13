"""Catch-game imitation. OpenAI-Codex_pixel_learning, OpenAI-Codex_learning_package."""

from __future__ import annotations

from collections import deque
from heapq import nsmallest
from math import isfinite
from typing import NamedTuple


class _Sample(NamedTuple):
    timestamp: float
    dx: float
    dy: float
    action: int | float


def _number(value: float) -> float:
    if type(value) not in (float, int):
        raise ValueError("Expected a finite number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError("Value outside numeric range") from exc
    if not isfinite(value):
        raise ValueError("Expected a finite number")
    return value


def _position(dx: float, dy: float) -> tuple[float, float]:
    dx, dy = _number(dx), _number(dy)
    if dy < 0:
        raise ValueError("Vertical distance must be nonnegative")
    return dx, dy


class PlayStyle:
    """Fit a bounded nearest-neighbor policy from discrete or continuous controls."""

    MIN_SAMPLES = 12
    CAPACITY = 2048
    CONTINUOUS_CONFLICT_MAGNITUDE = 0.5
    CONTINUOUS_CONFLICT_VOTES_PER_DIRECTION = 3

    def __init__(self) -> None:
        self._ticks: deque[_Sample] = deque(maxlen=self.CAPACITY)
        self._model: tuple[_Sample, ...] = ()
        self.teach_quality = None

    @property
    def sample_count(self) -> int:
        return len(self._ticks)

    @property
    def latest_timestamp(self) -> float:
        """Return the last raw recording time, or zero for an empty policy."""
        return self._ticks[-1].timestamp if self._ticks else 0.0

    @property
    def ready(self) -> bool:
        return bool(self._model)

    def trained_samples(self) -> tuple[tuple[float, float, float, int], ...]:
        """Return only frozen model examples, with time relative to the first tick."""
        if not self.ready:
            raise ValueError("Train the policy before exporting it")
        start = self._model[0].timestamp
        return tuple((t.timestamp - start, t.dx, t.dy, t.action) for t in self._model)

    def recorded_samples(self) -> tuple[tuple[float, float, float, int | float], ...]:
        """Return all current examples on a relative timeline, including unfrozen rows."""
        if not self._ticks:
            return ()
        start = self._ticks[0].timestamp
        return tuple((tick.timestamp - start, tick.dx, tick.dy, tick.action)
                     for tick in self._ticks)

    def clear(self) -> None:
        self._ticks.clear()
        self._model = ()
        self.teach_quality = None

    def record(self, timestamp: float, dx: float, dy: float, action: int | float) -> None:
        """Record one manual tick, including idle. Use monotonic seconds."""
        timestamp = _number(timestamp)
        dx, dy = _position(dx, dy)
        if self._ticks and timestamp < self._ticks[-1].timestamp:
            raise ValueError("Timestamps must be nondecreasing")
        if type(action) not in (int, float):
            raise ValueError("Action must be a finite control value")
        try:
            numeric_action = float(action)
        except OverflowError as exc:
            raise ValueError("Action is outside numeric range") from exc
        if not isfinite(numeric_action) or not -1 <= numeric_action <= 1:
            raise ValueError("Action must be finite and between -1 and 1")
        if type(action) is float:
            action = numeric_action
        self._ticks.append(_Sample(timestamp, dx, dy, action))

    def train(self) -> bool:
        """Freeze recent demonstrations until the next training or reset."""
        enough = self.sample_count >= self.MIN_SAMPLES
        diverse = len({tick.action for tick in self._ticks}) >= 2
        self._model = tuple(self._ticks) if enough and diverse else ()
        return self.ready

    def record_and_train(self, timestamp: float, dx: float, dy: float,
                         action: int | float) -> bool:
        """Append a label and train without losing the previous frozen model on error."""
        previous_ticks = tuple(self._ticks)
        previous_model = self._model
        previous_quality = self.teach_quality
        self.record(timestamp, dx, dy, action)
        try:
            trained = self.train()
        except Exception:
            self._ticks = deque(previous_ticks, maxlen=self.CAPACITY)
            self._model = previous_model
            self.teach_quality = previous_quality
            raise
        if not trained and previous_model:
            self._ticks = deque(previous_ticks, maxlen=self.CAPACITY)
            self._model = previous_model
            self.teach_quality = previous_quality
        return trained

    def predict(self, dx: float, dy: float) -> int | float | None:
        """Return a discrete int or continuous float prediction, or None without support."""
        dx, dy = _position(dx, dy)
        if not self.ready:
            return None

        # Horizontal alignment matters more than altitude in this fixed canvas.
        # Require three observations inside the 48 x 120 pixel support ellipse.
        def neighbors():
            for tick in self._model:
                x = (tick.dx - dx) / 48
                y = (tick.dy - dy) / 120
                distance = x * x + y * y
                if distance <= 1:
                    yield distance, tick.action

        nearby = list(neighbors())
        if len(nearby) < 3:
            return None
        # Include all ties at the boundary so repeated poses do not favor
        # the first demonstration when later attempts contradict it.
        cutoff = nsmallest(7, (distance for distance, _ in nearby))[-1]
        if any(type(tick.action) is float for tick in self._model):
            weighted = [
                (1 / (0.04 + distance), action)
                for distance, action in nearby if distance <= cutoff
            ]
            denominator = sum(weight for weight, _ in weighted)
            if denominator <= 0:
                return None
            return max(-1.0, min(1.0,
                                 sum(weight * action for weight, action in weighted) / denominator))
        votes = {-1: 0.0, 0: 0.0, 1: 0.0}
        for distance, action in nearby:
            if distance <= cutoff:
                votes[action] += 1 / (0.04 + distance)
        winner = max(votes, key=votes.get)
        return winner if votes[winner] >= 0.6 * sum(votes.values()) else None

    def predict_supported(self, dx: float, dy: float) -> int | float | None:
        """Abstain only when repeated labels conflict at the exact same pose."""
        dx, dy = _position(dx, dy)
        prediction = self.predict(dx, dy)
        if prediction is None or type(prediction) is int or not self.ready:
            return prediction

        same_pose = [
            float(tick.action) for tick in self._model
            if tick.dx == dx and tick.dy == dy
        ]
        negative = [action for action in same_pose
                    if action <= -self.CONTINUOUS_CONFLICT_MAGNITUDE]
        positive = [action for action in same_pose
                    if action >= self.CONTINUOUS_CONFLICT_MAGNITUDE]
        if (len(negative) >= self.CONTINUOUS_CONFLICT_VOTES_PER_DIRECTION
                and len(positive) >= self.CONTINUOUS_CONFLICT_VOTES_PER_DIRECTION):
            negative_strength = sum(abs(action) for action in negative)
            positive_strength = sum(positive)
            directional_strength = negative_strength + positive_strength
            majority = max(negative_strength, positive_strength) / directional_strength
            if majority < 0.8:
                return None
        return prediction
