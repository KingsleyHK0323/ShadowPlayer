"""Read-only summaries of bounded Teach observations. OpenAI-Codex."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import isfinite

MAX_ROWS = 2048
SOURCES = frozenset(("manual_keyboard", "manual_pointer", "manual_game_controller", "mixed"))
VIEWS = frozenset(("all", "direction_changes", "reversals", "zero_starts", "zeros"))


@dataclass(frozen=True, slots=True)
class ReviewRow:
    """One original observation and facts about its immediate predecessor."""

    index: int
    timestamp: float
    dx: float
    dy: float
    action: int | float
    source: str
    direction: int
    previous_index: int | None
    elapsed_ms: float | None
    delta_dx: float | None
    delta_dy: float | None
    segment_start: bool
    direction_changed: bool
    reversal: bool
    entered_zero: bool
    left_zero: bool
    zero_start: bool
    magnitude_changed: bool
    action_type_changed: bool
    source_changed: bool


@dataclass(frozen=True, slots=True)
class TeachReview:
    """An immutable review of the supplied rows in their original order."""

    rows: tuple[ReviewRow, ...]
    source_counts: tuple[tuple[str, int], ...]
    direction_indices: tuple[int, ...]
    reversal_indices: tuple[int, ...]
    zero_start_indices: tuple[int, ...]
    zero_indices: tuple[int, ...]
    entered_zero_count: int
    left_zero_count: int
    magnitude_change_count: int


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("Teach review contains an invalid number")
    if type(value) is float and not isfinite(value):
        raise ValueError("Teach review contains a non-finite number")
    return float(value)


def _direction(action):
    return -1 if action < 0 else 1 if action > 0 else 0


def review_teach_rows(rows, sample_sources, *, segment_starts=()):
    """Review B21 rows without inferring input events or crossing omitted intervals.

    Times are seconds. Elapsed time is the distance between observations, including
    at a segment boundary. Deltas and transition flags are unavailable at a boundary.
    """
    if (type(rows) is not tuple or type(sample_sources) is not tuple
            or len(rows) != len(sample_sources) or len(rows) > MAX_ROWS):
        raise ValueError("Teach rows and sources must be aligned bounded tuples")
    if any(type(source) is not str or source not in SOURCES for source in sample_sources):
        raise ValueError("Teach review contains an unsupported source")
    if (type(segment_starts) is not tuple or len(segment_starts) > len(rows)
            or any(type(i) is not int or not 0 <= i < len(rows) for i in segment_starts)
            or (segment_starts and segment_starts[0] != 0)
            or any(a >= b for a, b in zip(segment_starts, segment_starts[1:]))):
        raise ValueError("Teach segment starts are invalid")
    boundaries = set(segment_starts or (0,))
    result = []
    counts = {}
    directions, reversals, zero_starts, zeros = [], [], [], []
    entered = left = magnitudes = 0
    for index, (row, source) in enumerate(zip(rows, sample_sources)):
        if type(row) is not tuple or len(row) != 4:
            raise ValueError("Teach review requires four values per row")
        timestamp = _number(row[0], 0, 3600)
        dx = _number(row[1], -480, 480)
        dy = _number(row[2], 0, 300)
        action = row[3]
        if type(action) is int:
            if action not in (-1, 0, 1):
                raise ValueError("Discrete Teach actions must be -1, 0 or 1")
        elif type(action) is float:
            _number(action, -1, 1)
        else:
            raise ValueError("Teach actions must be integers or finite continuous values")
        previous = result[-1] if result else None
        if previous is not None and timestamp < previous.timestamp:
            raise ValueError("Teach observation times must not decrease")
        direction = _direction(action)
        boundary = index in boundaries
        adjacent = previous is not None and not boundary
        changed = adjacent and direction != previous.direction
        reversal = adjacent and direction * previous.direction == -1
        enter_zero = adjacent and direction == 0 and previous.direction != 0
        leave_zero = adjacent and direction != 0 and previous.direction == 0
        zero_start = direction == 0 and (boundary or previous is None or previous.direction != 0)
        magnitude = adjacent and direction == previous.direction and abs(action) != abs(previous.action)
        item = ReviewRow(
            index, timestamp, dx, dy, action, source, direction,
            index - 1 if previous is not None else None,
            (timestamp - previous.timestamp) * 1000 if previous is not None else None,
            dx - previous.dx if adjacent else None, dy - previous.dy if adjacent else None,
            boundary, bool(changed), bool(reversal), bool(enter_zero), bool(leave_zero),
            zero_start, bool(magnitude),
            bool(adjacent and type(action) is not type(previous.action)),
            bool(adjacent and source != previous.source),
        )
        result.append(item)
        counts[source] = counts.get(source, 0) + 1
        if changed:
            directions.append(index)
        if reversal:
            reversals.append(index)
        if zero_start:
            zero_starts.append(index)
        if direction == 0:
            zeros.append(index)
        entered += bool(enter_zero)
        left += bool(leave_zero)
        magnitudes += bool(magnitude)
    return TeachReview(tuple(result), tuple(sorted(counts.items())), tuple(directions),
                       tuple(reversals), tuple(zero_starts), tuple(zeros),
                       entered, left, magnitudes)


def filter_teach_review(review, *, view="all", source=None):
    """Return original zero-based indices without changing any row's neighbours."""
    if not isinstance(review, TeachReview) or type(view) is not str or view not in VIEWS:
        raise ValueError("The Teach review view is invalid")
    if source is not None and (type(source) is not str or source not in SOURCES):
        raise ValueError("The Teach review source is invalid")
    indices = {
        "all": range(len(review.rows)),
        "direction_changes": review.direction_indices,
        "reversals": review.reversal_indices,
        "zero_starts": review.zero_start_indices,
        "zeros": review.zero_indices,
    }[view]
    return tuple(i for i in indices if source is None or review.rows[i].source == source)


def navigate_teach_review(indices, current, step):
    """Find the next or previous original index without wrapping at the ends."""
    if (type(indices) is not tuple or len(indices) > MAX_ROWS
            or any(type(i) is not int or not 0 <= i < MAX_ROWS for i in indices)
            or any(a >= b for a, b in zip(indices, indices[1:]))
            or (current is not None and (type(current) is not int or not 0 <= current < MAX_ROWS))
            or type(step) is not int or step not in (-1, 1)):
        raise ValueError("The Teach review navigation is invalid")
    if not indices:
        return None
    if current is None:
        return indices[0] if step == 1 else indices[-1]
    position = bisect_right(indices, current) if step == 1 else bisect_left(indices, current) - 1
    return indices[position] if 0 <= position < len(indices) else None


# Signature: OpenAI-Codex
