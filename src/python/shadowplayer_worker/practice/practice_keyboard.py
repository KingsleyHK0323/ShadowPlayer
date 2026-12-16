"""Immutable discrete keyboard policy for offline practice only.

OpenAI-Codex_ml_practice
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from typing import Sequence


ALGORITHM_VERSION = "shadowplayer-practice-keyboard-cart/1"
MIN_SAMPLES = 12
MAX_SAMPLES = 2048
MAX_TIMESTAMP = 3600.0
MAX_ABS_DX = 480.0
MAX_DY = 300.0
MAX_DEPTH = 5
MIN_LEAF_SAMPLES = 5
ELLIPSE_DX = 48.0
ELLIPSE_DY = 120.0
MIN_NEIGHBORS = 3
MIN_PURITY_NUMERATOR = 4
MIN_PURITY_DENOMINATOR = 5
ACTION_ORDER = (-1, 0, 1)
SOURCE = "manual_keyboard"

_POLICY_SEAL = object()
_RULES = (
    ("actions", ACTION_ORDER),
    ("action_type", "exact-int"),
    ("coordinate_bounds", (("dx", -MAX_ABS_DX, MAX_ABS_DX), ("dy", 0.0, MAX_DY))),
    ("depth_root", 0),
    ("ellipse", (ELLIPSE_DX, ELLIPSE_DY, True)),
    ("features", ("dx", "dy")),
    ("feature_order", ("dx", "dy")),
    ("max_depth", MAX_DEPTH),
    ("min_leaf_samples", MIN_LEAF_SAMPLES),
    ("min_neighbors", MIN_NEIGHBORS),
    ("min_samples", MIN_SAMPLES),
    ("purity", (MIN_PURITY_NUMERATOR, MIN_PURITY_DENOMINATOR)),
    ("sample_source", SOURCE),
    ("split_criterion", "minimum-weighted-multiclass-gini-exact-integer-ratio"),
    ("split_midpoint", "exact rational midpoint of adjacent values"),
    ("timestamp_max", MAX_TIMESTAMP),
    ("timestamp_order", "nondecreasing"),
    ("tie_break", ("dx_before_dy", "lowest_threshold", "action_-1_then_0_then_1")),
)


@dataclass(frozen=True, slots=True)
class _Leaf:
    sample_indices: tuple[int, ...]
    action_counts: tuple[int, int, int]
    action: int


@dataclass(frozen=True, slots=True)
class _Split:
    feature: int
    threshold: Fraction
    left: _Leaf | _Split
    right: _Leaf | _Split


_Node = _Leaf | _Split


def _finite_number(value: object, name: str, low: float, high: float) -> int | float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be an int or float, never bool")
    if value < low or value > high:
        raise ValueError(f"{name} is outside the supported range")
    if type(value) is float and not isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


def _action_index(action: int) -> int:
    return action + 1


def _majority(counts: tuple[int, int, int] | list[int]) -> int:
    winner = max(range(3), key=lambda index: counts[index])
    return ACTION_ORDER[winner]


def _typed_value(value: int | float) -> dict[str, str]:
    if type(value) is int:
        return {"type": "int", "value": str(value)}
    return {"type": "float", "value": repr(value)}


def _policy_digest(rows: tuple[tuple[int | float, int | float, int | float, int], ...],
                   sources: tuple[str, ...]) -> str:
    payload = {
        "algorithm": ALGORITHM_VERSION,
        "rules": _RULES,
        "rows": [[_typed_value(value) for value in row[:3]] + [{"type": "int", "value": str(row[3])}]
                 for row in rows],
        "sample_sources": sources,
    }
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _counts_for(indices: Sequence[int], rows: tuple[tuple[int | float, int | float, int | float, int], ...]) -> tuple[int, int, int]:
    counts = [0, 0, 0]
    for index in indices:
        counts[_action_index(rows[index][3])] += 1
    return counts[0], counts[1], counts[2]


def _best_split(indices: tuple[int, ...],
                rows: tuple[tuple[int | float, int | float, int | float, int], ...]) -> tuple[int, float] | None:
    """Return the exact minimum-weighted-Gini split using integer ratios."""
    total = len(indices)
    if total < MIN_LEAF_SAMPLES * 2:
        return None
    parent_counts = _counts_for(indices, rows)
    parent_squares = sum(count * count for count in parent_counts)
    if sum(count > 0 for count in parent_counts) <= 1:
        return None

    best_feature = -1
    best_threshold = 0.0
    best_score_numerator = -1
    best_score_denominator = 1

    for feature in (0, 1):
        ordered = sorted((rows[index][feature + 1], index) for index in indices)
        left_counts = [0, 0, 0]
        for position, (value, sample_index) in enumerate(ordered[:-1]):
            left_counts[_action_index(rows[sample_index][3])] += 1
            next_value = ordered[position + 1][0]
            if value == next_value:
                continue
            left_size = position + 1
            right_size = total - left_size
            if left_size < MIN_LEAF_SAMPLES or right_size < MIN_LEAF_SAMPLES:
                continue
            right_counts = [parent_counts[i] - left_counts[i] for i in range(3)]
            left_squares = sum(count * count for count in left_counts)
            right_squares = sum(count * count for count in right_counts)

            # Minimizing weighted Gini is equivalent to maximizing this exact ratio.
            score_numerator = left_squares * right_size + right_squares * left_size
            score_denominator = left_size * right_size
            if score_numerator * total <= parent_squares * score_denominator:
                continue
            threshold = (Fraction(value) + Fraction(next_value)) / 2

            better = best_feature < 0
            if not better:
                left_score = score_numerator * best_score_denominator
                right_score = best_score_numerator * score_denominator
                if left_score > right_score:
                    better = True
                elif left_score == right_score and (feature, threshold) < (best_feature, best_threshold):
                    better = True
            if better:
                best_feature = feature
                best_threshold = threshold
                best_score_numerator = score_numerator
                best_score_denominator = score_denominator

    if best_feature < 0:
        return None
    return best_feature, best_threshold


def _build_tree(indices: tuple[int, ...], depth: int,
                rows: tuple[tuple[int | float, int | float, int | float, int], ...]) -> _Node:
    counts = _counts_for(indices, rows)
    leaf = _Leaf(indices, counts, _majority(counts))
    if depth >= MAX_DEPTH:
        return leaf
    split = _best_split(indices, rows)
    if split is None:
        return leaf
    feature, threshold = split
    left_indices = tuple(index for index in indices if rows[index][feature + 1] <= threshold)
    right_indices = tuple(index for index in indices if rows[index][feature + 1] > threshold)
    if len(left_indices) < MIN_LEAF_SAMPLES or len(right_indices) < MIN_LEAF_SAMPLES:
        return leaf
    return _Split(
        feature,
        threshold,
        _build_tree(left_indices, depth + 1, rows),
        _build_tree(right_indices, depth + 1, rows),
    )


def _route(root: _Node, dx: int | float, dy: int | float) -> _Leaf:
    node = root
    while isinstance(node, _Split):
        coordinate = dx if node.feature == 0 else dy
        node = node.left if coordinate <= node.threshold else node.right
    return node


class KeyboardPracticePolicy:
    """A sealed, immutable CART policy trained only from manual keyboard rows."""

    __slots__ = ("_root", "_rows", "_exact_conflicts", "_sha256")

    def __init__(self, root: _Node, rows: tuple[tuple[int | float, int | float, int | float, int], ...],
                 exact_conflicts: frozenset[tuple[int | float, int | float]], digest: str,
                 *, _seal: object):
        if _seal is not _POLICY_SEAL:
            raise TypeError("Use KeyboardPracticePolicy.fit to create policies")
        object.__setattr__(self, "_root", root)
        object.__setattr__(self, "_rows", rows)
        object.__setattr__(self, "_exact_conflicts", exact_conflicts)
        object.__setattr__(self, "_sha256", digest)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("KeyboardPracticePolicy is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("KeyboardPracticePolicy is immutable")

    def __deepcopy__(self, memo: dict[int, object]) -> KeyboardPracticePolicy:
        return self

    @property
    def ready(self) -> bool:
        return True

    @property
    def sample_count(self) -> int:
        return len(self._rows)

    @property
    def sha256(self) -> str:
        return self._sha256

    @classmethod
    def fit(cls, rows: Sequence[Sequence[int | float]], *,
            sample_sources: Sequence[str]) -> KeyboardPracticePolicy:
        if type(rows) not in (list, tuple):
            raise ValueError("rows must be a list or tuple")
        if not MIN_SAMPLES <= len(rows) <= MAX_SAMPLES:
            raise ValueError("rows must contain 12 through 2048 examples")
        if type(sample_sources) not in (list, tuple) or len(sample_sources) != len(rows):
            raise ValueError("sample_sources must match rows")
        if any(type(source) is not str or source != SOURCE for source in sample_sources):
            raise ValueError("Every sample source must be manual_keyboard")

        validated = []
        previous_timestamp: int | float | None = None
        actions_by_pose: dict[tuple[int | float, int | float], set[int]] = {}
        for index, row in enumerate(rows):
            if type(row) not in (list, tuple) or len(row) != 4:
                raise ValueError(f"row {index} must contain timestamp, dx, dy, action")
            timestamp = _finite_number(row[0], "timestamp", 0.0, MAX_TIMESTAMP)
            dx = _finite_number(row[1], "dx", -MAX_ABS_DX, MAX_ABS_DX)
            dy = _finite_number(row[2], "dy", 0.0, MAX_DY)
            if previous_timestamp is not None and timestamp < previous_timestamp:
                raise ValueError("timestamps must be nondecreasing")
            if type(row[3]) is not int or row[3] not in ACTION_ORDER:
                raise ValueError("action must be an int in {-1, 0, 1}")
            action = row[3]
            previous_timestamp = timestamp
            validated.append((timestamp, dx, dy, action))
            actions_by_pose.setdefault((dx, dy), set()).add(action)

        frozen_rows = tuple(validated)
        sources = tuple(sample_sources)
        conflicts = frozenset(pose for pose, actions in actions_by_pose.items() if len(actions) > 1)
        root = _build_tree(tuple(range(len(frozen_rows))), 0, frozen_rows)
        digest = _policy_digest(frozen_rows, sources)
        return cls(root, frozen_rows, conflicts, digest, _seal=_POLICY_SEAL)

    def _predict(self, dx: int | float, dy: int | float) -> tuple[int | None, str]:
        dx = _finite_number(dx, "dx", -MAX_ABS_DX, MAX_ABS_DX)
        dy = _finite_number(dy, "dy", 0.0, MAX_DY)
        if (dx, dy) in self._exact_conflicts:
            return None, "conflicting_actions"

        nearby = []
        for index, row in enumerate(self._rows):
            delta_x = (row[1] - dx) / ELLIPSE_DX
            delta_y = (row[2] - dy) / ELLIPSE_DY
            if delta_x * delta_x + delta_y * delta_y <= 1.0:
                nearby.append(index)
        if len(nearby) < MIN_NEIGHBORS:
            return None, "insufficient_support"

        leaf = _route(self._root, dx, dy)
        leaf_indices = set(leaf.sample_indices)
        local = [index for index in nearby if index in leaf_indices]
        if len(local) < MIN_NEIGHBORS:
            return None, "insufficient_support"

        leaf_majority = leaf.action
        leaf_class_count = leaf.action_counts[_action_index(leaf_majority)]
        if leaf_class_count * MIN_PURITY_DENOMINATOR < len(leaf.sample_indices) * MIN_PURITY_NUMERATOR:
            return None, "conflicting_actions"

        local_counts = _counts_for(local, self._rows)
        local_majority = _majority(local_counts)
        local_class_count = local_counts[_action_index(local_majority)]
        if (local_majority != leaf_majority
                or local_class_count * MIN_PURITY_DENOMINATOR < len(local) * MIN_PURITY_NUMERATOR):
            return None, "conflicting_actions"
        return leaf_majority, "supported"

    def predict_supported_with_reason(self, dx: int | float, dy: int | float) -> tuple[int | None, str]:
        return self._predict(dx, dy)

    def predict_supported(self, dx: int | float, dy: int | float) -> int | None:
        return self._predict(dx, dy)[0]

    def predict(self, dx: int | float, dy: int | float) -> int | None:
        return self._predict(dx, dy)[0]


__all__ = ("KeyboardPracticePolicy", "ALGORITHM_VERSION")
