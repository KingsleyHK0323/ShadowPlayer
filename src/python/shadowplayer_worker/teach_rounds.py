"""Transactional appends for explicitly confirmed manual Teach rounds.

OpenAI-Codex_beta_teach_data
"""

from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite

if __package__:
    from .human_input import TEACH_QUALITY_SCHEMA
    from .learning_review import ReviewedExample, SOURCE_CATEGORIES
    from .play_style import PlayStyle
    from .temporal_imitation import MIN_SAMPLES as TEMPORAL_MIN_SAMPLES
    from .temporal_imitation import TemporalImitation
else:
    from human_input import TEACH_QUALITY_SCHEMA
    from learning_review import ReviewedExample, SOURCE_CATEGORIES
    from play_style import PlayStyle
    from temporal_imitation import MIN_SAMPLES as TEMPORAL_MIN_SAMPLES
    from temporal_imitation import TemporalImitation


MAX_REVISION = 2_147_483_647
MAX_IDENTIFIER_LENGTH = 256
PACKAGE_MAX_TIME = 3600.0
PACKAGE_MAX_DX = 480.0
PACKAGE_MAX_DY = 300.0
MANUAL_SOURCES = frozenset({
    "manual_keyboard", "manual_pointer", "manual_game_controller", "mixed",
})
ROUND_REASONS = frozenset({
    "complete", "stop", "escape", "focus", "page", "unavailable",
    "capture", "capacity", "invalid", "close",
})
QUALITY_FIELDS = frozenset({
    "schema", "observations", "direction_labels", "merged_short_press_intervals",
    "merged_short_press_extra_taps", "ambiguous_skipped_intervals",
})
QUALITY_COUNT_FIELDS = QUALITY_FIELDS - {"schema"}


@dataclass(frozen=True, slots=True)
class TeachRoundOutcome:
    """One bounded capture result; incomplete outcomes are inspect-only."""

    round_id: int
    base_revision: int
    rows: tuple
    sample_sources: tuple[str, ...]
    completed: bool
    reason: str
    quality: tuple = ()
    omitted_count: int = 0
    segment_starts: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class RoundState:
    """The current immutable-by-convention local learning snapshot."""

    revision: int
    play_style: PlayStyle
    temporal_policy: TemporalImitation | None
    examples: tuple[ReviewedExample, ...]


@dataclass(frozen=True, slots=True)
class AppendPlan:
    """A candidate state bound to the exact snapshot from which it was built."""

    state: RoundState
    temporal_added: int
    temporal_message: str
    added_count: int
    outcome: TeachRoundOutcome
    temporal_choice: bool
    committable: bool
    _base_fingerprint: str
    _candidate_fingerprint: str
    _seal: str


@dataclass(frozen=True, slots=True)
class UndoToken:
    """Single-use-by-revision snapshot needed to restore one committed append."""

    _previous_state: RoundState
    _previous_fingerprint: str
    _committed_revision: int
    _committed_fingerprint: str
    _seal: str


@dataclass(frozen=True, slots=True)
class CommittedRound:
    state: RoundState
    undo_token: UndoToken
    outcome: TeachRoundOutcome
    added_count: int
    temporal_added: int


def _finite_number(value, name, *, low=None, high=None):
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} is outside the supported range") from exc
    if not isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    if low is not None and number < low:
        raise ValueError(f"{name} is below the supported range")
    if high is not None and number > high:
        raise ValueError(f"{name} is above the supported range")
    return number


def _typed(value, depth=0):
    """Encode safe values with container and numeric types retained for hashing."""
    if depth > 32:
        raise ValueError("Learning state is nested too deeply")
    if value is None:
        return ["none"]
    if type(value) is bool:
        return ["bool", value]
    if type(value) is int:
        if abs(value) > 10**100:
            raise ValueError("Learning state contains an unbounded integer")
        return ["int", value]
    if type(value) is float:
        if not isfinite(value):
            raise ValueError("Learning state contains a non-finite number")
        return ["float", value]
    if type(value) is str:
        if len(value) > 4096:
            raise ValueError("Learning state contains oversized text")
        return ["str", value]
    if type(value) is tuple:
        if len(value) > 8192:
            raise ValueError("Learning state contains an oversized tuple")
        return ["tuple", [_typed(item, depth + 1) for item in value]]
    if type(value) is list:
        if len(value) > 8192:
            raise ValueError("Learning state contains an oversized list")
        return ["list", [_typed(item, depth + 1) for item in value]]
    if type(value) is dict:
        if len(value) > 256 or any(type(key) is not str for key in value):
            raise ValueError("Learning state contains invalid metadata")
        return ["dict", [[key, _typed(value[key], depth + 1)]
                         for key in sorted(value)]]
    raise ValueError("Learning state contains unsupported metadata")


def _hash_document(value):
    try:
        encoded = json.dumps(
            value, allow_nan=False, ensure_ascii=True, separators=(",", ":"),
            sort_keys=True,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError, OverflowError, RecursionError) as exc:
        raise ValueError("Learning state cannot be fingerprinted") from exc
    if len(encoded) > 2 * 1024 * 1024:
        raise ValueError("Learning state is too large to fingerprint")
    return sha256(encoded).hexdigest()


def _hash_value(value):
    return _hash_document(_typed(value))


def _row_values(row, *, name):
    if type(row) is not tuple or len(row) != 4:
        raise ValueError(f"{name} must contain timestamp, dx, dy, and action")
    timestamp = _finite_number(row[0], f"{name} timestamp", low=0, high=PACKAGE_MAX_TIME)
    dx = _finite_number(row[1], f"{name} dx", low=-PACKAGE_MAX_DX, high=PACKAGE_MAX_DX)
    dy = _finite_number(row[2], f"{name} dy", low=0, high=PACKAGE_MAX_DY)
    action = row[3]
    if type(action) is int:
        if action not in (-1, 0, 1):
            raise ValueError(f"{name} discrete action must be -1, 0, or 1")
    elif type(action) is float:
        if not isfinite(action) or not -1.0 <= action <= 1.0:
            raise ValueError(f"{name} continuous action must be finite and between -1 and 1")
    else:
        raise ValueError(f"{name} action must be an int or float, never bool")
    return timestamp, dx, dy, action


def _quality_dict(quality, row_count):
    if type(quality) is not tuple:
        raise ValueError("Teach quality must be an empty tuple or sorted summary pairs")
    if not quality:
        return None
    pairs = []
    for pair in quality:
        if type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str:
            raise ValueError("Teach quality entries must be key-value pairs")
        pairs.append(pair)
    keys = tuple(pair[0] for pair in pairs)
    if keys != tuple(sorted(keys)) or len(set(keys)) != len(keys):
        raise ValueError("Teach quality entries must be uniquely sorted")
    summary = dict(pairs)
    if set(summary) != QUALITY_FIELDS:
        raise ValueError("Teach quality fields do not match HumanInputTimeline")
    if summary["schema"] != TEACH_QUALITY_SCHEMA or type(summary["schema"]) is not str:
        raise ValueError("Teach quality schema is unsupported")
    for key in QUALITY_COUNT_FIELDS:
        value = summary[key]
        if type(value) is not int or value < 0 or value > 2048 * 255:
            raise ValueError("Teach quality counters must be bounded nonnegative integers")
    if summary["observations"] != row_count:
        raise ValueError("Teach quality observations must match this round only")
    if summary["direction_labels"] > summary["observations"]:
        raise ValueError("Teach quality directional labels exceed observations")
    intervals = summary["merged_short_press_intervals"]
    extras = summary["merged_short_press_extra_taps"]
    if intervals > summary["observations"] or extras < intervals or extras > 255 * intervals:
        raise ValueError("Teach quality merged-press counters are inconsistent")
    if summary["ambiguous_skipped_intervals"] > summary["observations"]:
        raise ValueError("Teach quality ambiguous intervals exceed observations")
    return summary


def _validate_outcome(outcome):
    if type(outcome) is not TeachRoundOutcome:
        raise ValueError("Expected a TeachRoundOutcome")
    if type(outcome.round_id) is not int or outcome.round_id <= 0:
        raise ValueError("Teach round ID must be a positive integer")
    if type(outcome.base_revision) is not int or outcome.base_revision < 0:
        raise ValueError("Teach round base revision must be a nonnegative integer")
    if outcome.base_revision > MAX_REVISION:
        raise ValueError("Teach round base revision exceeds the supported range")
    if type(outcome.rows) is not tuple or type(outcome.sample_sources) is not tuple:
        raise ValueError("Teach rows and sample sources must be tuples")
    if len(outcome.rows) != len(outcome.sample_sources):
        raise ValueError("Every Teach row must have exactly one source")
    if (type(outcome.omitted_count) is not int or outcome.omitted_count < 0
            or len(outcome.rows) + outcome.omitted_count > PlayStyle.CAPACITY):
        raise ValueError("Teach observation counts are invalid")
    starts = outcome.segment_starts
    if (type(starts) is not tuple
            or any(type(index) is not int or not 0 <= index < len(outcome.rows)
                   for index in starts)
            or any(left >= right for left, right in zip(starts, starts[1:]))
            or (starts and starts[0] != 0)
            or (outcome.omitted_count and outcome.rows and not starts)
            or len(starts) > outcome.omitted_count + 1):
        raise ValueError("Teach segment starts are invalid")
    if outcome.omitted_count and outcome.quality:
        raise ValueError("Filtered Teach rows cannot use the legacy quality summary")
    if type(outcome.completed) is not bool:
        raise ValueError("Teach round completion must be boolean")
    if type(outcome.reason) is not str or outcome.reason not in ROUND_REASONS:
        raise ValueError("Teach round reason is unsupported")
    if outcome.completed != (outcome.reason == "complete"):
        raise ValueError("Only a complete round may be marked completed")
    previous = None
    for index, row in enumerate(outcome.rows):
        parsed = _row_values(row, name=f"Teach row {index + 1}")
        if previous is None and parsed[0] != 0:
            raise ValueError("Teach round timestamps must start at zero")
        if previous is not None and parsed[0] <= previous:
            raise ValueError("Teach round timestamps must strictly increase")
        previous = parsed[0]
    if any(type(source) is not str or source not in MANUAL_SOURCES
           for source in outcome.sample_sources):
        raise ValueError("Teach rows must have manual input provenance")
    _quality_dict(outcome.quality, len(outcome.rows))
    return outcome


def _same_action(left, right):
    return type(left) is type(right) and left == right


def _same_row(left, right):
    return (len(left) == len(right)
            and all(left[index] == right[index] for index in range(3))
            and _same_action(left[3], right[3]))


def _validate_state(state):
    if type(state) is not RoundState:
        raise ValueError("Expected a RoundState")
    if type(state.revision) is not int or not 0 <= state.revision <= MAX_REVISION:
        raise ValueError("Round state revision is invalid")
    policy = state.play_style
    if type(policy) is not PlayStyle:
        raise ValueError("Round state PlayStyle model is invalid")
    if type(state.examples) is not tuple:
        raise ValueError("Round state examples must be a tuple")
    if len(state.examples) > PlayStyle.CAPACITY or policy.sample_count != len(state.examples):
        raise ValueError("Reviewed examples do not match PlayStyle capacity")
    try:
        recorded = tuple(policy.recorded_samples())
    except Exception as exc:
        raise ValueError("PlayStyle samples cannot be read") from exc
    if len(recorded) != len(state.examples):
        raise ValueError("Reviewed examples do not match the PlayStyle rows")
    if recorded and recorded[0][0] != 0:
        raise ValueError("PlayStyle sample timeline must begin at zero")
    ticks = getattr(policy, "_ticks", None)
    if type(ticks) is not deque or len(ticks) != len(recorded):
        raise ValueError("PlayStyle raw sample storage does not match its public rows")
    raw_origin = ticks[0].timestamp if ticks else 0.0
    if ticks:
        raw_origin = _finite_number(raw_origin, "PlayStyle raw timestamp origin")
    for index, (tick, row) in enumerate(zip(ticks, recorded)):
        raw_timestamp = _finite_number(tick.timestamp, "PlayStyle raw timestamp")
        previous_raw = (_finite_number(ticks[index - 1].timestamp, "PlayStyle raw timestamp")
                        if index else None)
        if ((previous_raw is not None and raw_timestamp < previous_raw)
                or raw_timestamp - raw_origin != row[0]
                or tick.dx != row[1] or tick.dy != row[2]
                or not _same_action(tick.action, row[3])):
            raise ValueError("PlayStyle raw ticks diverge from its public rows")
    if type(getattr(policy, "teach_quality", None)) not in (dict, type(None)):
        raise ValueError("PlayStyle quality metadata is invalid")
    if getattr(policy, "teach_quality", None) is not None:
        quality = getattr(policy, "teach_quality")
        if any(type(key) is not str for key in quality) or set(quality) != QUALITY_FIELDS:
            raise ValueError("PlayStyle quality metadata fields are invalid")
        observations = quality.get("observations")
        if type(observations) is not int or observations < 0:
            raise ValueError("PlayStyle quality observation count is invalid")
        _quality_dict(tuple(sorted(quality.items())), observations)

    identifiers = set()
    temporal_items = []
    prior_sample_time = None
    for index, (item, model_row) in enumerate(zip(state.examples, recorded)):
        if type(item) is not ReviewedExample:
            raise ValueError("Round examples must be ReviewedExample values")
        if type(item.example_id) is not str or not item.example_id or len(item.example_id) > MAX_IDENTIFIER_LENGTH:
            raise ValueError("Reviewed example ID is invalid")
        if item.example_id in identifiers:
            raise ValueError("Reviewed example IDs must be unique")
        identifiers.add(item.example_id)
        if type(item.source_category) is not str or item.source_category not in SOURCE_CATEGORIES:
            raise ValueError("Reviewed example source category is invalid")
        if type(item.row) is not tuple:
            raise ValueError("Reviewed example row must be a tuple")
        row = _row_values(item.row, name=f"Reviewed example {index + 1}")
        model_row = _row_values(tuple(model_row), name=f"PlayStyle row {index + 1}")
        if not _same_row(row, model_row):
            raise ValueError("Reviewed examples diverge from PlayStyle samples")
        if prior_sample_time is not None and row[0] < prior_sample_time:
            raise ValueError("Existing PlayStyle timestamps are not monotonic")
        prior_sample_time = row[0]
        if item.round_completed is not None and type(item.round_completed) is not bool:
            raise ValueError("Reviewed example completion metadata is invalid")
        if item.source_category == "reviewed_ai_annotation":
            if type(item.ai_mode) is not str or item.ai_mode not in ("local", "cloud", "unknown"):
                raise ValueError("Reviewed AI example mode is invalid")
        elif item.ai_mode is not None:
            raise ValueError("Non-AI examples must not carry an AI mode")
        has_order = item.temporal_order is not None
        has_segment = item.temporal_segment is not None
        if has_order != has_segment:
            raise ValueError("Temporal order and segment must be present together")
        if has_order:
            if (type(item.temporal_order) is not int or item.temporal_order < 0
                    or item.temporal_order > MAX_REVISION
                    or type(item.temporal_segment) is not int or item.temporal_segment < 0
                    or item.temporal_segment > MAX_REVISION):
                raise ValueError("Temporal mapping metadata is invalid")
            if (item.source_category in ("unknown", "reviewed_ai_annotation")
                    or type(row[3]) is not int):
                raise ValueError("AI, unknown, and continuous rows cannot be temporal samples")
            temporal_items.append((index, item))

    if policy.ready:
        try:
            trained = tuple(policy.trained_samples())
        except Exception as exc:
            raise ValueError("PlayStyle frozen model cannot be read") from exc
        if (len(trained) != len(recorded)
                or any(not _same_row(_row_values(tuple(a), name="Frozen PlayStyle row"),
                                     _row_values(tuple(b), name="Recorded PlayStyle row"))
                       for a, b in zip(trained, recorded))):
            raise ValueError("Frozen PlayStyle model does not match current samples")
    elif len(recorded) >= PlayStyle.MIN_SAMPLES and len({row[3] for row in recorded}) >= 2:
        raise ValueError("PlayStyle is unexpectedly untrained for its current samples")

    temporal = state.temporal_policy
    if temporal is not None and type(temporal) is not TemporalImitation:
        raise ValueError("Round state temporal model is invalid")
    if temporal is None:
        if temporal_items:
            raise ValueError("Temporal example mappings require a temporal model")
    else:
        if not temporal_items:
            raise ValueError("Temporal model has no reviewed sample mapping")
        temporal_items.sort(key=lambda pair: pair[1].temporal_order)
        orders = tuple(item.temporal_order for _index, item in temporal_items)
        if (len(set(orders)) != len(orders)
                or any(orders[i] >= orders[i + 1] for i in range(len(orders) - 1))):
            raise ValueError("Temporal example order is not strictly increasing")
        if any(temporal_items[i][0] >= temporal_items[i + 1][0]
               for i in range(len(temporal_items) - 1)):
            raise ValueError("Temporal samples must follow the PlayStyle row order")
        segments = tuple(item.temporal_segment for _index, item in temporal_items)
        if any(segments[i] > segments[i + 1] for i in range(len(segments) - 1)):
            raise ValueError("Temporal segments must be monotonic")
        try:
            checkpoint = temporal.to_dict()
            restored = TemporalImitation.from_dict(deepcopy(checkpoint))
            canonical_checkpoint = restored.to_dict()
        except Exception as exc:
            raise ValueError("Temporal model checkpoint is invalid") from exc
        if _typed(checkpoint) != _typed(canonical_checkpoint):
            raise ValueError("Temporal model checkpoint is not canonical")
        samples = checkpoint.get("samples")
        model_segments = checkpoint.get("segments")
        if (type(samples) is not list or type(model_segments) is not list
                or len(samples) != len(temporal_items)
                or len(model_segments) != len(temporal_items)):
            raise ValueError("Temporal checkpoint does not match reviewed sample mappings")
        first_time = temporal_items[0][1].row[0]
        expected_partition = []
        for prior, current in zip(temporal_items, temporal_items[1:]):
            prior_item, current_item = prior[1], current[1]
            expected_partition.append(
                current_item.temporal_order != prior_item.temporal_order + 1
                or current_item.temporal_segment != prior_item.temporal_segment
            )
        actual_partition = [a != b for a, b in zip(model_segments, model_segments[1:])]
        if tuple(expected_partition) != tuple(actual_partition):
            raise ValueError("Temporal segments do not match reviewed segment boundaries")
        for temporal_row, (_index, item) in zip(samples, temporal_items):
            row = item.row
            if (type(temporal_row) is not list or len(temporal_row) != 4
                    or temporal_row[0] != row[0] - first_time
                    or tuple(temporal_row[1:]) != tuple(row[1:])):
                raise ValueError("Temporal examples diverge from reviewed PlayStyle rows")
    return recorded


def _state_document(state):
    recorded = tuple(state.play_style.recorded_samples())
    trained = tuple(state.play_style.trained_samples()) if state.play_style.ready else ()
    raw_ticks = tuple(
        (tick.timestamp, tick.dx, tick.dy, tick.action)
        for tick in state.play_style._ticks
    )
    extras = {
        key: value for key, value in vars(state.play_style).items()
        if key not in {"_ticks", "_model"}
    }
    temporal = None
    if state.temporal_policy is not None:
        temporal = {
            "checkpoint": state.temporal_policy.to_dict(),
            "runtime": {
                "last_observation": getattr(state.temporal_policy, "_last_observation", None),
                "expired": getattr(state.temporal_policy, "_expired", None),
            },
        }
    examples = tuple(
        (item.example_id, item.row, item.source_category, item.temporal_order,
         item.temporal_segment, item.round_completed, item.ai_mode)
        for item in state.examples
    )
    return {
        "revision": state.revision,
        "recorded": _typed(recorded),
        "raw_ticks": _typed(raw_ticks),
        "trained": _typed(trained),
        "policy_extra": _typed(extras),
        "temporal": _typed(temporal),
        "examples": _typed(examples),
    }


def _state_fingerprint(state):
    _validate_state(state)
    return _hash_document(_state_document(state))


def _outcome_fingerprint(outcome):
    return _hash_document(_typed((
        outcome.round_id, outcome.base_revision, outcome.rows,
        outcome.sample_sources, outcome.completed, outcome.reason, outcome.quality,
        outcome.omitted_count, outcome.segment_starts,
    )))


def _plan_seal(base_fingerprint, candidate_fingerprint, outcome_fingerprint,
               temporal_choice, temporal_added, temporal_message, added_count,
               committable):
    return _hash_document([
        base_fingerprint, candidate_fingerprint, outcome_fingerprint,
        temporal_choice, temporal_added, temporal_message, added_count, committable,
    ])


def _token_seal(previous_fingerprint, committed_revision, committed_fingerprint):
    return _hash_document([previous_fingerprint, committed_revision, committed_fingerprint])


def _same_partition_from_examples(items):
    groups = []
    group = -1
    previous = None
    for item in items:
        if (previous is None
                or item.temporal_order != previous.temporal_order + 1
                or item.temporal_segment != previous.temporal_segment):
            group += 1
        groups.append(group)
        previous = item
    return tuple(groups)


def _fresh_example_ids(examples, round_id, count):
    used = {item.example_id for item in examples}
    prefix = f"teach-round-{round_id}-sample-"
    if any(value.startswith(f"teach-round-{round_id}-") for value in used):
        raise ValueError("Teach round ID was already used in this state")
    result = []
    number = 1
    while len(result) < count:
        candidate = f"{prefix}{number:04d}"
        number += 1
        if candidate not in used:
            if len(candidate) > MAX_IDENTIFIER_LENGTH:
                raise ValueError("Generated sample ID is too long")
            result.append(candidate)
            used.add(candidate)
    return tuple(result)


def _temporal_segment_limitation(rows):
    if not rows:
        return "this round contains no new rows"
    if any(type(row[3]) is not int for row in rows):
        return "this round contains continuous labels"
    if len(rows) < TEMPORAL_MIN_SAMPLES:
        return f"this round has fewer than {TEMPORAL_MIN_SAMPLES} new rows"
    if len({row[3] for row in rows}) < 2:
        return "this round has fewer than two distinct action values"
    return None


def _build_candidate(snapshot, outcome, temporal_choice):
    current = snapshot.play_style
    existing_rows = tuple(current.recorded_samples())
    added_count = len(outcome.rows)
    if len(existing_rows) + added_count > PlayStyle.CAPACITY:
        raise ValueError("PlayStyle capacity would be exceeded; no examples were dropped")
    if not added_count:
        raise ValueError("A completed Teach round must add at least one labeled row")
    temporal_limitation = _temporal_segment_limitation(outcome.rows)
    if temporal_choice and temporal_limitation is not None:
        raise ValueError(
            f"The new temporal segment must contain at least {TEMPORAL_MIN_SAMPLES} discrete rows "
            f"and at least two distinct action values; {temporal_limitation}; "
            "choose False to keep only PlayStyle"
        )

    ids = _fresh_example_ids(snapshot.examples, outcome.round_id, added_count)
    candidate_policy = deepcopy(current)
    candidate_policy.clear()
    for row in existing_rows:
        candidate_policy.record(*row)
    old_tail = existing_rows[-1][0] if existing_rows else 0.0
    appended_examples = []
    for index, (row, source, example_id) in enumerate(
            zip(outcome.rows, outcome.sample_sources, ids)):
        relative_time, dx, dy, action = row
        combined_time = (old_tail + 0.4) + relative_time if existing_rows else relative_time
        if combined_time > PACKAGE_MAX_TIME:
            raise ValueError("Combined sample timeline exceeds the v5 package time limit")
        candidate_policy.record(combined_time, dx, dy, action)
        appended_examples.append(ReviewedExample(
            example_id,
            (combined_time, float(dx), float(dy), action),
            source,
            None,
            None,
            True,
            None,
        ))

    if not candidate_policy.train():
        raise ValueError(
            "The combined examples are not trainable; at least 12 rows and two distinct actions are required"
        )
    # The old per-round counters cannot describe a combined corpus.
    candidate_policy.teach_quality = None
    recorded_after = tuple(candidate_policy.recorded_samples())
    all_examples = tuple(snapshot.examples) + tuple(
        ReviewedExample(
            item.example_id,
            (recorded_after[len(snapshot.examples) + index][0],
             recorded_after[len(snapshot.examples) + index][1],
             recorded_after[len(snapshot.examples) + index][2],
             recorded_after[len(snapshot.examples) + index][3]),
            item.source_category, item.temporal_order, item.temporal_segment,
            item.round_completed, item.ai_mode,
        )
        for index, item in enumerate(appended_examples)
    )

    temporal_added = 0
    temporal_message = "New rows remain outside the temporal model."
    temporal_policy = deepcopy(snapshot.temporal_policy)
    if temporal_policy is not None:
        temporal_policy.reset()
    if temporal_choice:
        if any(type(row[3]) is not int for row in outcome.rows):
            raise ValueError("Temporal training requires discrete labels; choose False to keep only PlayStyle")
        existing_temporal = tuple(
            item for item in snapshot.examples if item.temporal_order is not None
        )
        existing_temporal = tuple(sorted(existing_temporal, key=lambda item: item.temporal_order))
        if any(item.source_category in ("unknown", "reviewed_ai_annotation")
               or type(item.row[3]) is not int for item in existing_temporal):
            raise ValueError("Existing temporal rows are invalid; choose False to keep the current temporal model")
        last_order = max((item.temporal_order for item in existing_temporal), default=-1)
        last_segment = max((item.temporal_segment for item in existing_temporal), default=-1)
        starts = outcome.segment_starts or (0,)
        if last_order + added_count > MAX_REVISION or last_segment + len(starts) > MAX_REVISION:
            raise ValueError("Temporal mapping revision capacity is exhausted")
        segment = last_segment
        start_set = frozenset(starts)
        new_temporal = []
        for index, item in enumerate(all_examples[-added_count:]):
            if index in start_set:
                segment += 1
            new_temporal.append(ReviewedExample(
                item.example_id, item.row, item.source_category,
                last_order + index + 1, segment,
                item.round_completed, item.ai_mode,
            ))
        new_temporal_examples = tuple(new_temporal)
        all_examples = all_examples[:-added_count] + new_temporal_examples
        temporal_examples = existing_temporal + new_temporal_examples
        if len(temporal_examples) > 2048:
            raise ValueError("Temporal capacity would be exceeded")
        segments = _same_partition_from_examples(temporal_examples)
        temporal_origin = temporal_examples[0].row[0]
        captured = tuple(
            (item.row[0] - temporal_origin, item.row[1], item.row[2], item.row[3])
            for item in temporal_examples
        )
        try:
            temporal_policy = TemporalImitation.fit(captured, segments)
        except (ValueError, OverflowError) as exc:
            raise ValueError(
                f"The complete discrete segment cannot train a temporal model ({exc}); choose False to keep only PlayStyle"
            ) from exc
        temporal_added = added_count
        temporal_message = (
            f"Added {temporal_added} discrete manual rows in a new temporal segment"
            f" sequence of {len(starts)} segment(s)."
        )
    else:
        if temporal_limitation is not None:
            temporal_message = (
                f"The prior temporal model was preserved; {temporal_limitation}, "
                "so none of this round's rows were added to it."
                if snapshot.temporal_policy is not None else
                f"Temporal training was not selected; {temporal_limitation}, "
                "so none of this round's rows are covered by a temporal model."
            )
        else:
            temporal_message = (
                "The prior temporal model was preserved; new rows were not added to it."
                if snapshot.temporal_policy is not None else
                "Temporal training was not selected; new rows remain outside a temporal model."
            )

    if snapshot.revision >= MAX_REVISION:
        raise ValueError("Round state revision capacity is exhausted")
    candidate_state = RoundState(
        snapshot.revision + 1,
        candidate_policy,
        temporal_policy,
        all_examples,
    )
    _validate_state(candidate_state)
    return candidate_state, temporal_added, temporal_message, added_count


def prepare_round_append(snapshot: RoundState, outcome: TeachRoundOutcome,
                         temporal_choice: bool) -> AppendPlan:
    """Build an isolated candidate; call only after the user confirms a completed round."""
    _validate_state(snapshot)
    _validate_outcome(outcome)
    if type(temporal_choice) is not bool:
        raise ValueError("Temporal training choice must be explicit true or false")
    if outcome.base_revision != snapshot.revision:
        raise ValueError("Teach round was captured against a stale base revision")
    base_fingerprint = _state_fingerprint(snapshot)
    if not outcome.completed:
        candidate = deepcopy(snapshot)
        candidate_fingerprint = _state_fingerprint(candidate)
        outcome_fingerprint = _outcome_fingerprint(outcome)
        message = "This interrupted round is inspect-only and cannot be committed."
        seal = _plan_seal(
            base_fingerprint, candidate_fingerprint, outcome_fingerprint,
            temporal_choice, 0, message, 0, False,
        )
        return AppendPlan(
            candidate, 0, message, 0, outcome, temporal_choice, False,
            base_fingerprint, candidate_fingerprint, seal,
        )

    candidate, temporal_added, temporal_message, added_count = _build_candidate(
        snapshot, outcome, temporal_choice,
    )
    candidate_fingerprint = _state_fingerprint(candidate)
    outcome_fingerprint = _outcome_fingerprint(outcome)
    seal = _plan_seal(
        base_fingerprint, candidate_fingerprint, outcome_fingerprint,
        temporal_choice, temporal_added, temporal_message, added_count, True,
    )
    return AppendPlan(
        candidate, temporal_added, temporal_message, added_count, outcome,
        temporal_choice, True, base_fingerprint, candidate_fingerprint, seal,
    )


def commit_round_append(current: RoundState, plan: AppendPlan) -> CommittedRound:
    """Commit only a complete, unchanged plan against the exact current snapshot."""
    if type(plan) is not AppendPlan or type(plan.committable) is not bool or not plan.committable:
        raise ValueError("Interrupted Teach rounds cannot be committed")
    current_fingerprint = _state_fingerprint(current)
    if current.revision != plan.outcome.base_revision or current_fingerprint != plan._base_fingerprint:
        raise ValueError("Teach append plan is stale; the current state changed")
    if not plan.outcome.completed:
        raise ValueError("Only a complete Teach round can be committed")
    _validate_outcome(plan.outcome)
    candidate_fingerprint = _state_fingerprint(plan.state)
    outcome_fingerprint = _outcome_fingerprint(plan.outcome)
    expected_seal = _plan_seal(
        plan._base_fingerprint, candidate_fingerprint, outcome_fingerprint,
        plan.temporal_choice, plan.temporal_added, plan.temporal_message,
        plan.added_count, plan.committable,
    )
    if (candidate_fingerprint != plan._candidate_fingerprint
            or expected_seal != plan._seal):
        raise ValueError("Teach append plan was changed after preparation")
    if (plan.state.revision != current.revision + 1
            or plan.added_count != len(plan.outcome.rows)
            or plan.temporal_added not in (0, plan.added_count)):
        raise ValueError("Teach append plan metadata is inconsistent")

    previous_state = deepcopy(current)
    previous_fingerprint = _state_fingerprint(previous_state)
    committed_state = deepcopy(plan.state)
    committed_fingerprint = _state_fingerprint(committed_state)
    seal = _token_seal(previous_fingerprint, committed_state.revision, committed_fingerprint)
    token = UndoToken(
        previous_state, previous_fingerprint, committed_state.revision,
        committed_fingerprint, seal,
    )
    return CommittedRound(
        committed_state, token, plan.outcome, plan.added_count, plan.temporal_added,
    )


def undo_round_append(current: RoundState, token: UndoToken) -> RoundState:
    """Restore a verified prior model and examples while advancing the revision."""
    if type(token) is not UndoToken:
        raise ValueError("Expected an undo token from a committed Teach round")
    current_fingerprint = _state_fingerprint(current)
    expected_seal = _token_seal(
        token._previous_fingerprint, token._committed_revision,
        token._committed_fingerprint,
    )
    if expected_seal != token._seal:
        raise ValueError("Undo token was modified")
    if (current.revision != token._committed_revision
            or current_fingerprint != token._committed_fingerprint):
        raise ValueError("Undo token is stale or does not match the current state")
    previous = token._previous_state
    previous_fingerprint = _state_fingerprint(previous)
    if previous_fingerprint != token._previous_fingerprint:
        raise ValueError("Undo snapshot was modified")
    if current.revision >= MAX_REVISION:
        raise ValueError("Round state revision capacity is exhausted")
    restored = RoundState(
        current.revision + 1,
        deepcopy(previous.play_style),
        deepcopy(previous.temporal_policy),
        tuple(deepcopy(previous.examples)),
    )
    _validate_state(restored)
    return restored
