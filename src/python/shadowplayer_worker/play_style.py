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
    action: int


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
    """Fit a bounded nearest-neighbor policy from observed manual ticks."""

    MIN_SAMPLES = 12
    CAPACITY = 2048

    def __init__(self) -> None:
        self._ticks: deque[_Sample] = deque(maxlen=self.CAPACITY)
        self._model: tuple[_Sample, ...] = ()
        self.teach_quality = None

    @property
    def sample_count(self) -> int:
        return len(self._ticks)

    @property
    def ready(self) -> bool:
        return bool(self._model)

    def trained_samples(self) -> tuple[tuple[float, float, float, int], ...]:
        """Return only frozen model examples, with time relative to the first tick."""
        if not self.ready:
            raise ValueError("Train the policy before exporting it")
        start = self._model[0].timestamp
        return tuple((t.timestamp - start, t.dx, t.dy, t.action) for t in self._model)

    def clear(self) -> None:
        self._ticks.clear()
        self._model = ()
        self.teach_quality = None

    def record(self, timestamp: float, dx: float, dy: float, action: int) -> None:
        """Record one manual tick, including idle. Use monotonic seconds."""
        timestamp = _number(timestamp)
        dx, dy = _position(dx, dy)
        if self._ticks and timestamp < self._ticks[-1].timestamp:
            raise ValueError("Timestamps must be nondecreasing")
        if type(action) is not int or action not in (-1, 0, 1):
            raise ValueError("Action must be -1, 0, or 1")
        self._ticks.append(_Sample(timestamp, dx, dy, action))

    def train(self) -> bool:
        """Freeze recent demonstrations until the next training or reset."""
        enough = self.sample_count >= self.MIN_SAMPLES
        diverse = len({tick.action for tick in self._ticks}) >= 2
        self._model = tuple(self._ticks) if enough and diverse else ()
        return self.ready

    def predict(self, dx: float, dy: float) -> int | None:
        """Return the local majority action, or None for insufficient evidence."""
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
        votes = {-1: 0.0, 0: 0.0, 1: 0.0}
        for distance, action in nearby:
            if distance <= cutoff:
                votes[action] += 1 / (0.04 + distance)
        winner = max(votes, key=votes.get)
        return winner if votes[winner] >= 0.6 * sum(votes.values()) else None
