"""Opt-in numeric temporal imitation from explicitly labeled observations.

OpenAI-Codex_beta_temporal
"""

from __future__ import annotations

from collections import Counter, defaultdict
from math import isfinite
import json


SCHEMA = "shadowplayer-temporal-imitation/1"
ALGORITHM = "observed-dx-velocity-thresholds/1"
MAX_SAMPLES = 2048
MIN_SAMPLES = 12
MAX_CHECKPOINT_BYTES = 512 * 1024
MAX_ABS_TIMESTAMP = 1_000_000_000_000.0
MAX_TIME_SPAN = 1_000_000.0
MAX_ABS_POSITION = 1_000_000.0
MIN_POSITIVE_DT = 1e-9
MAX_FRAME_GAP = 0.1
MIN_TRAINING_ACCURACY = 0.8
MIN_LOCAL_NEIGHBORS = 3
MAX_SPEED_RATIO = 1.7
ACTION_SET = frozenset((-1, 0, 1))


def _number(value, name, limit):
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} is outside the supported numeric range") from exc
    if not isfinite(number) or abs(number) > limit:
        raise ValueError(f"{name} is outside the supported numeric range")
    return number


def _action(value):
    if type(value) is not int or value not in ACTION_SET:
        raise ValueError("Actions must be integer labels -1, 0, or 1")
    return value


def _canonical_json(value):
    try:
        encoded = json.dumps(
            value,
            allow_nan=False,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError, OverflowError, RecursionError) as exc:
        raise ValueError("Checkpoint must contain bounded JSON values") from exc
    if len(encoded) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint is too large")
    return encoded


def _median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return ordered[middle - 1] / 2.0 + ordered[middle] / 2.0


def _project(dx, vx, horizon_index, median_dt, polarity):
    horizon = (horizon_index / 8.0) * median_dt
    result = polarity * (dx + horizon * vx)
    if not isfinite(result):
        raise ValueError("Projected training feature is outside numeric range")
    return round(result, 6)


def _threshold_candidates(projected_rows):
    """Return the best two-threshold fit for one projected feature column."""
    grouped = defaultdict(lambda: [0, 0, 0])
    for z_value, action in projected_rows:
        grouped[z_value][action + 1] += 1

    values = sorted(grouped)
    bins = [grouped[value] for value in values]
    bin_count = len(values)
    gaps = [values[index + 1] - values[index]
            for index in range(bin_count - 1)]
    edge_gap = min(gaps) if gaps else 1.0

    def cut_value(index):
        if index == 0:
            return values[0] - (gaps[0] if gaps else edge_gap) / 2.0
        if index == bin_count:
            return values[-1] + (gaps[-1] if gaps else edge_gap) / 2.0
        return values[index - 1] / 2.0 + values[index] / 2.0

    def cut_width(index):
        if not gaps:
            return edge_gap
        if index == 0:
            return gaps[0]
        if index == bin_count:
            return gaps[-1]
        return gaps[index - 1]

    prefix = [[0] * (bin_count + 1) for _ in range(3)]
    for index, counts in enumerate(bins, start=1):
        for action_index in range(3):
            prefix[action_index][index] = (
                prefix[action_index][index - 1] + counts[action_index]
            )

    minus_prefix, zero_prefix, plus_prefix = prefix
    total_plus = plus_prefix[-1]
    best_lower = None
    best_upper = None

    for upper_index in range(bin_count + 1):
        lower_value = minus_prefix[upper_index] - zero_prefix[upper_index]
        lower_threshold = cut_value(upper_index)
        lower_width = cut_width(upper_index)
        lower_key = (
            lower_value,
            lower_width,
            -abs(lower_threshold),
            -upper_index,
        )
        if best_lower is None or lower_key > best_lower[0]:
            best_lower = (lower_key, upper_index, lower_threshold, lower_width)

        _lower_key, lower_index, lower_threshold, lower_width = best_lower
        correct = (
            _lower_key[0]
            + zero_prefix[upper_index]
            - plus_prefix[upper_index]
            + total_plus
        )
        upper_threshold = cut_value(upper_index)
        upper_width = cut_width(upper_index)
        candidate_key = (
            correct,
            min(lower_width, upper_width),
            -abs(lower_threshold + upper_threshold),
            -upper_index,
            -lower_index,
        )
        if best_upper is None or candidate_key > best_upper[0]:
            best_upper = (
                candidate_key,
                lower_threshold,
                upper_threshold,
                correct,
            )

    _key, lo, hi, correct = best_upper
    return lo, hi, correct


def _fit_classifier(features, median_dt):
    best = None
    for horizon_index in range(-24, 25):
        for polarity in (-1, 1):
            projected = [
                (_project(dx, vx, horizon_index, median_dt, polarity), action)
                for dx, _dy, vx, action in features
            ]
            lo, hi, correct = _threshold_candidates(projected)
            candidate_key = (correct, -abs(horizon_index), polarity)
            if best is None or candidate_key > best[0]:
                best = (
                    candidate_key,
                    horizon_index,
                    polarity,
                    lo,
                    hi,
                    correct,
                )

    _key, horizon_index, polarity, lo, hi, correct = best
    accuracy = correct / len(features)
    if accuracy < MIN_TRAINING_ACCURACY:
        raise ValueError("Demonstrations do not support a reliable temporal policy")
    return {
        "horizon_index": horizon_index,
        "polarity": polarity,
        "lo": lo,
        "hi": hi,
        "median_dt": median_dt,
        "training_accuracy": accuracy,
        "max_abs_vx": max(abs(row[2]) for row in features),
        "supported_actions": sorted({row[3] for row in features}),
        "sample_count": len(features),
    }


def _validate_conflicts(features):
    votes = defaultdict(Counter)
    for dx, dy, vx, action in features:
        votes[(dx, dy, round(vx, 5))][action] += 1
    for counts in votes.values():
        total = sum(counts.values())
        if max(counts.values()) / total < MIN_TRAINING_ACCURACY:
            raise ValueError("Demonstrations conflict at an identical observed state")


def _prepare_samples(captured_samples, segments):
    if type(captured_samples) not in (list, tuple):
        raise ValueError("captured_samples must be a list or tuple")
    if not MIN_SAMPLES <= len(captured_samples) <= MAX_SAMPLES:
        raise ValueError("Demonstration count is outside the supported range")
    if segments is None:
        segment_values = [0] * len(captured_samples)
    else:
        if type(segments) not in (list, tuple) or len(segments) != len(captured_samples):
            raise ValueError("segments must match the demonstration count")
        segment_values = []
        previous_segment = -1
        for segment in segments:
            if (type(segment) is not int or segment < 0
                    or segment > 2_147_483_647 or segment < previous_segment):
                raise ValueError("Segment IDs must be bounded, nonnegative, and monotonic")
            segment_values.append(segment)
            previous_segment = segment

    parsed = []
    previous_timestamp = None
    previous_segment = None
    for index, row in enumerate(captured_samples):
        if type(row) not in (list, tuple) or len(row) != 4:
            raise ValueError("Each demonstration must contain timestamp, dx, dy, and action")
        timestamp = _number(row[0], "timestamp", MAX_ABS_TIMESTAMP)
        dx = _number(row[1], "dx", MAX_ABS_POSITION)
        dy = _number(row[2], "dy", MAX_ABS_POSITION)
        action = _action(row[3])
        if dy < 0:
            raise ValueError("dy must be nonnegative")
        segment = segment_values[index]
        if previous_timestamp is not None and timestamp < previous_timestamp:
            raise ValueError("Timestamps must be monotonic")
        if previous_timestamp is not None and timestamp == previous_timestamp:
            prior = parsed[-1]
            if (dx, dy, action, segment) != (prior[1], prior[2], prior[3], prior[4]):
                raise ValueError("A repeated timestamp cannot describe a different frame")
            continue
        if previous_segment is not None and segment < previous_segment:
            raise ValueError("Segment IDs must be monotonic")
        parsed.append((timestamp, dx, dy, action, segment))
        previous_timestamp = timestamp
        previous_segment = segment

    if len(parsed) < MIN_SAMPLES:
        raise ValueError("Too few distinct demonstration timestamps")
    if parsed[-1][0] - parsed[0][0] > MAX_TIME_SPAN:
        raise ValueError("Demonstration time span is too large")

    origin = parsed[0][0]
    normalized = tuple(
        (row[0] - origin, row[1], row[2], row[3]) for row in parsed
    )
    normalized_segments = tuple(row[4] for row in parsed)
    return normalized, normalized_segments


def _training_features(samples, segments):
    continuous_deltas = []
    features = []
    previous = None
    previous_segment = None
    for sample, segment in zip(samples, segments):
        timestamp, dx, dy, action = sample
        vx = 0.0
        if previous is not None:
            prev_timestamp, prev_dx, prev_dy = previous
            elapsed = timestamp - prev_timestamp
            if elapsed <= 0 or not isfinite(elapsed):
                raise ValueError("Training timestamps must increase between frames")
            if elapsed < MIN_POSITIVE_DT:
                raise ValueError("Training timestamps are too close to distinguish frames")
            continuous = segment == previous_segment and elapsed <= MAX_FRAME_GAP
            if continuous:
                continuous_deltas.append(elapsed)
                if dy <= prev_dy:
                    vx = (dx - prev_dx) / elapsed
                    if not isfinite(vx):
                        raise ValueError("Observed training velocity is outside numeric range")
        features.append((dx, dy, vx, action))
        previous = (timestamp, dx, dy)
        previous_segment = segment
    if not continuous_deltas:
        raise ValueError("Demonstrations do not contain continuous positive time differences")
    median_dt = _median(continuous_deltas)
    if not isfinite(median_dt) or median_dt <= 0:
        raise ValueError("Median frame interval is invalid")
    return tuple(features), median_dt


class TemporalImitation:
    """Fit and run a bounded three-action policy from visible numeric features."""

    def __init__(self):
        raise TypeError("Use TemporalImitation.fit() or TemporalImitation.from_dict()")

    @classmethod
    def fit(cls, captured_samples, segments=None):
        """Fit from ``(timestamp, dx, dy, action)`` demonstration rows."""
        samples, segment_ids = _prepare_samples(captured_samples, segments)
        features, median_dt = _training_features(samples, segment_ids)
        supported = {row[3] for row in features}
        if len(supported) < 2:
            raise ValueError("Demonstrations must contain at least two action labels")
        _validate_conflicts(features)
        parameters = _fit_classifier(features, median_dt)

        instance = object.__new__(cls)
        instance._samples = samples
        instance._segments = segment_ids
        instance._features = features
        instance._parameters = parameters
        instance._last_observation = None
        instance._expired = False
        return instance

    def reset(self):
        """Discard only the runtime observation history and expired state."""
        self._last_observation = None
        self._expired = False

    def _supported(self, dx, dy):
        neighbors = 0
        for sample_dx, sample_dy, _vx, _action in self._features:
            x = (sample_dx - dx) / 48.0
            y = (sample_dy - dy) / 120.0
            if x * x + y * y <= 1.0:
                neighbors += 1
        return neighbors >= MIN_LOCAL_NEIGHBORS

    def _classify(self, dx, dy, vx):
        parameters = self._parameters
        if not self._supported(dx, dy):
            return None
        trained_speed = parameters["max_abs_vx"]
        if abs(vx) > MAX_SPEED_RATIO * trained_speed:
            return None
        z_value = _project(
            dx,
            vx,
            parameters["horizon_index"],
            parameters["median_dt"],
            parameters["polarity"],
        )
        if z_value < parameters["lo"]:
            action = -1
        elif z_value > parameters["hi"]:
            action = 1
        else:
            action = 0
        if action not in parameters["supported_actions"]:
            return None
        return action

    def observe(self, timestamp, dx, dy):
        """Classify one observation, or abstain when its temporal context is unsafe."""
        timestamp = _number(timestamp, "timestamp", MAX_ABS_TIMESTAMP)
        dx = _number(dx, "dx", MAX_ABS_POSITION)
        dy = _number(dy, "dy", MAX_ABS_POSITION)
        if dy < 0:
            raise ValueError("dy must be nonnegative")
        if self._expired:
            return None

        previous = self._last_observation
        vx = 0.0
        if previous is not None:
            previous_timestamp, previous_dx, previous_dy = previous
            if timestamp < previous_timestamp:
                raise ValueError("Observation timestamps must be monotonic")
            if timestamp == previous_timestamp:
                return None
            elapsed = timestamp - previous_timestamp
            if elapsed < MIN_POSITIVE_DT:
                raise ValueError("Observation timestamps are too close to distinguish frames")
            if elapsed > MAX_FRAME_GAP:
                self._last_observation = None
                self._expired = True
                return None
            if dy <= previous_dy:
                vx = (dx - previous_dx) / elapsed
                if not isfinite(vx):
                    self._last_observation = None
                    self._expired = True
                    return None

        self._last_observation = (timestamp, dx, dy)
        return self._classify(dx, dy, vx)

    def _model_dict(self):
        parameters = self._parameters
        return {
            "horizon_index": parameters["horizon_index"],
            "polarity": parameters["polarity"],
            "lo": parameters["lo"],
            "hi": parameters["hi"],
            "median_dt": parameters["median_dt"],
            "training_accuracy": parameters["training_accuracy"],
            "max_abs_vx": parameters["max_abs_vx"],
            "supported_actions": list(parameters["supported_actions"]),
            "sample_count": parameters["sample_count"],
        }

    def to_dict(self):
        """Return a bounded, runtime-state-free checkpoint suitable for JSON."""
        data = {
            "schema": SCHEMA,
            "algorithm": ALGORITHM,
            "samples": [list(sample) for sample in self._samples],
            "segments": list(self._segments),
            "model": self._model_dict(),
        }
        _canonical_json(data)
        return data

    @classmethod
    def from_dict(cls, data):
        """Reload only a strict checkpoint whose model refits identically."""
        if type(data) is not dict:
            raise ValueError("Checkpoint must be an object")
        if set(data) != {"schema", "algorithm", "samples", "segments", "model"}:
            raise ValueError("Checkpoint fields are invalid")
        if (type(data["schema"]) is not str or data["schema"] != SCHEMA
                or type(data["algorithm"]) is not str
                or data["algorithm"] != ALGORITHM):
            raise ValueError("Unsupported temporal model version")
        if type(data["samples"]) is not list or type(data["segments"]) is not list:
            raise ValueError("Checkpoint demonstrations are invalid")
        if not MIN_SAMPLES <= len(data["samples"]) <= MAX_SAMPLES:
            raise ValueError("Checkpoint demonstration count is invalid")
        if len(data["segments"]) != len(data["samples"]):
            raise ValueError("Checkpoint segment count does not match its demonstrations")
        if type(data["model"]) is not dict:
            raise ValueError("Checkpoint model parameters are invalid")

        expected_model_keys = {
            "horizon_index", "polarity", "lo", "hi", "median_dt",
            "training_accuracy", "max_abs_vx", "supported_actions", "sample_count",
        }
        if set(data["model"]) != expected_model_keys:
            raise ValueError("Checkpoint model fields are invalid")
        model = data["model"]
        if (type(model["horizon_index"]) is not int
                or not -24 <= model["horizon_index"] <= 24
                or type(model["polarity"]) is not int
                or model["polarity"] not in (-1, 1)):
            raise ValueError("Checkpoint temporal parameters are invalid")
        _number(model["lo"], "lo", 1e20)
        _number(model["hi"], "hi", 1e20)
        median_dt = _number(model["median_dt"], "median_dt", MAX_FRAME_GAP)
        accuracy = _number(model["training_accuracy"], "training_accuracy", 1.0)
        _number(model["max_abs_vx"], "max_abs_vx", 1e16)
        if median_dt <= 0 or accuracy < MIN_TRAINING_ACCURACY:
            raise ValueError("Checkpoint training statistics are invalid")
        if (type(model["supported_actions"]) is not list
                or not 2 <= len(model["supported_actions"]) <= 3):
            raise ValueError("Checkpoint supported actions are invalid")
        for supported_action in model["supported_actions"]:
            _action(supported_action)
        if (model["supported_actions"] != sorted(set(model["supported_actions"]))
                or type(model["sample_count"]) is not int
                or not MIN_SAMPLES <= model["sample_count"] <= MAX_SAMPLES):
            raise ValueError("Checkpoint model summary is invalid")
        if data["model"]["sample_count"] != len(data["samples"]):
            raise ValueError("Checkpoint sample count does not match its model")
        previous_timestamp = None
        for row in data["samples"]:
            if type(row) is not list or len(row) != 4:
                raise ValueError("Checkpoint sample rows are invalid")
            timestamp = _number(row[0], "timestamp", MAX_TIME_SPAN)
            if previous_timestamp is None:
                if timestamp != 0.0:
                    raise ValueError("Checkpoint timestamps must start at zero")
            elif timestamp <= previous_timestamp:
                raise ValueError("Checkpoint timestamps must be strictly increasing")
            previous_timestamp = timestamp
        restored = cls.fit(data["samples"], data["segments"])
        actual = restored._model_dict()
        _canonical_json(data)
        if _canonical_json(data["model"]) != _canonical_json(actual):
            raise ValueError("Checkpoint model parameters do not match its demonstrations")
        return restored
