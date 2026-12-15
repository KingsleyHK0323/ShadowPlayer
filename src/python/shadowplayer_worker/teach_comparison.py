"""Read-only comparison for a pending, uncommitted Signal Catch Teach round.

OpenAI-Codex_beta_teach_compare
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from typing import Callable, Literal

if __package__:
    from .play_style import PlayStyle
    from .temporal_imitation import MAX_FRAME_GAP, TemporalImitation
    from .teach_rounds import (
        MAX_REVISION,
        MANUAL_SOURCES,
        RoundState,
        TeachRoundOutcome,
        _validate_outcome,
        _validate_state,
    )
    from .visual_play import choose_action
else:
    from play_style import PlayStyle
    from temporal_imitation import MAX_FRAME_GAP, TemporalImitation
    from teach_rounds import (
        MAX_REVISION,
        MANUAL_SOURCES,
        RoundState,
        TeachRoundOutcome,
        _validate_outcome,
        _validate_state,
    )
    from visual_play import choose_action


TEACH_COMPARISON_SCHEMA = "shadowplayer-teach-comparison/1"
MAX_TEACH_COMPARISON_ROWS = 2048
_PLAY_STYLE_REASONS = frozenset({
    "supported", "untrained", "insufficient_support", "conflicting_actions",
})
_TEMPORAL_REASONS = frozenset({
    "supported", "unknown", "unavailable_model", "time_gap",
})
_SOURCE_ORDER = (
    "manual_keyboard",
    "manual_pointer",
    "manual_game_controller",
    "mixed",
)
_STRATEGY_ORDER = ("play_style", "temporal_imitation", "fixed_dx_rule")

ModelStatus = Literal["ready", "unavailable", "reference"]
StrategyName = Literal["play_style", "temporal_imitation", "fixed_dx_rule"]
Partition = Literal["all", "seen", "unseen", "source"]
TemporalContext = Literal["first_frame", "continuous", "gap_reset", "source_reset"]


class TeachComparisonCancelled(RuntimeError):
    """Raised when a cooperative cancellation callback requests termination."""


class StaleTeachComparisonError(ValueError):
    """Raised when the pending round was captured against another revision."""


@dataclass(frozen=True, slots=True)
class StrategyResult:
    """One strategy's response to a single visible position."""

    name: StrategyName
    model_status: ModelStatus
    prediction: int | float | None
    reason_code: str
    predicted_direction: int | None
    direction_match: bool | None
    absolute_magnitude_error: float | None
    temporal_context: str | None


@dataclass(frozen=True, slots=True)
class TeachComparisonRow:
    """A pending demonstration row and predictions made without its label."""

    row_number: int
    timestamp: float
    source_category: str
    dx: float
    dy: float
    seen_in_prior_state: bool
    demonstrated_action: int | float
    demonstrated_direction: int
    last_nonzero_demonstrated_direction: int | None
    is_zero_action: bool
    demonstrated_turn: bool
    play_style: StrategyResult
    temporal: StrategyResult
    fixed_dx_rule: StrategyResult
    segment_start: bool = False


@dataclass(frozen=True, slots=True)
class TimingEvent:
    """One adjacent direction transition and its conservative time association."""

    kind: str
    before: int
    after: int
    status: str
    demonstration_row: int | None
    prediction_row: int | None
    demonstration_time: float | None
    prediction_time: float | None
    offset_seconds: float | None
    wrong_direction: bool = False
    different_transition: bool = False


@dataclass(frozen=True, slots=True)
class TimingSummary:
    """Exact pair matches and unmatched events for one frozen strategy."""

    strategy: StrategyName
    model_status: ModelStatus
    comparable_pairs: int
    unknown_pairs: int
    demonstration_events: int
    prediction_events: int
    exact: int
    missed: int
    extra: int
    unknown: int
    events: tuple[TimingEvent, ...]


@dataclass(frozen=True, slots=True)
class StrategySummary:
    """Metrics over one explicit subset; every rate uses its full denominator."""

    strategy: StrategyName
    partition: Partition
    source_category: str | None
    denominator: int
    model_status: ModelStatus
    predicted_count: int
    direction_match_count: int
    direction_mismatch_count: int
    unknown_count: int
    unavailable_count: int
    coverage: float | None
    direction_accuracy: float | None
    float_magnitude_error_count: int
    float_magnitude_mae: float | None
    demonstrated_pause_count: int
    demonstrated_turn_count: int
    predicted_pause_count: int
    predicted_turn_count: int
    reason_counts: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class TeachComparison:
    """Immutable report for one completed but not-yet-appended Teach round."""

    schema: Literal["shadowplayer-teach-comparison/1"]
    state_revision: int
    round_id: int
    row_count: int
    play_style_status: Literal["ready", "unavailable"]
    temporal_status: Literal["ready", "unavailable"]
    rows: tuple[TeachComparisonRow, ...]
    summaries: tuple[StrategySummary, ...]
    timing: tuple[TimingSummary, ...] = ()


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is None:
        return
    result = cancelled()
    if type(result) is not bool:
        raise ValueError("cancelled callback must return a bool")
    if result:
        raise TeachComparisonCancelled("Teach comparison was cancelled")


def _direction(action: int | float) -> int:
    return 1 if action > 0 else -1 if action < 0 else 0


def _checked_prediction(value: object, name: str, *, discrete: bool = False) -> int | float | None:
    if value is None:
        return None
    if type(value) not in (int, float):
        raise RuntimeError(f"{name} returned a non-numeric prediction")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise RuntimeError(f"{name} returned an out-of-range prediction") from exc
    if not isfinite(numeric) or not -1 <= numeric <= 1:
        raise RuntimeError(f"{name} returned a prediction outside -1..1")
    if discrete and type(value) is not int:
        raise RuntimeError(f"{name} returned a non-discrete prediction")
    return value


def _strategy_result(
    name: StrategyName,
    model_status: ModelStatus,
    prediction: int | float | None,
    reason_code: str,
    *,
    temporal_context: str | None = None,
) -> StrategyResult:
    checked = _checked_prediction(
        prediction, name, discrete=name != "play_style",
    )
    if reason_code in ("supported", "fixed_rule") and model_status == "reference":
        if checked is None:
            raise RuntimeError(f"{name} returned an empty reference action")
        predicted_direction = _direction(checked)
    elif reason_code == "supported":
        if checked is None:
            raise RuntimeError(f"{name} marked an empty prediction as supported")
        predicted_direction = _direction(checked)
    else:
        if checked is not None:
            raise RuntimeError(f"{name} returned a prediction with an abstention reason")
        predicted_direction = None
    return StrategyResult(
        name,
        model_status,
        checked,
        reason_code,
        predicted_direction,
        None,
        None,
        temporal_context,
    )


def _same_continuous_segment(left: TeachComparisonRow, right: TeachComparisonRow) -> bool:
    return (
        not right.segment_start
        and left.source_category == right.source_category
        and 0 < right.timestamp - left.timestamp <= MAX_FRAME_GAP
    )


def _with_label(
    result: StrategyResult,
    demonstrated_action: int | float,
) -> StrategyResult:
    if result.prediction is None:
        return StrategyResult(
            result.name, result.model_status, None, result.reason_code,
            None, None, None, result.temporal_context,
        )
    demonstrated_direction = _direction(demonstrated_action)
    magnitude_error = None
    if type(result.prediction) is float and type(demonstrated_action) is float:
        magnitude_error = abs(abs(result.prediction) - abs(demonstrated_action))
    return StrategyResult(
        result.name,
        result.model_status,
        result.prediction,
        result.reason_code,
        result.predicted_direction,
        result.predicted_direction == demonstrated_direction,
        magnitude_error,
        result.temporal_context,
    )


def _summary_for(
    strategy: StrategyName,
    rows: tuple[TeachComparisonRow, ...],
    indices: tuple[int, ...],
    partition: Partition,
    source_category: str | None,
    model_status: ModelStatus,
) -> StrategySummary:
    row_attribute = {
        "play_style": "play_style",
        "temporal_imitation": "temporal",
        "fixed_dx_rule": "fixed_dx_rule",
    }[strategy]
    results = tuple(
        getattr(rows[index], row_attribute) for index in indices
    )
    denominator = len(indices)
    predicted_count = sum(result.prediction is not None for result in results)
    matches = sum(result.direction_match is True for result in results)
    mismatches = sum(result.direction_match is False for result in results)
    if model_status == "reference":
        unknown_count = unavailable_count = 0
    elif model_status == "unavailable":
        unknown_count = 0
        unavailable_count = denominator
    else:
        unknown_count = sum(result.prediction is None for result in results)
        unavailable_count = 0
    magnitude_errors = tuple(
        result.absolute_magnitude_error
        for result in results
        if result.absolute_magnitude_error is not None
    )
    reasons = Counter(result.reason_code for result in results)

    selected = set(indices)
    demonstrated_pause_count = sum(
        rows[index].is_zero_action for index in indices
    )
    demonstrated_turn_count = sum(
        rows[index].demonstrated_turn
        for index in indices
        if index > 0 and index - 1 in selected
    )
    predicted_pause_count = sum(
        result.prediction is not None and result.predicted_direction == 0
        for result in results
    )
    predicted_turn_count = 0
    for right_index in indices:
        left_index = right_index - 1
        if left_index not in selected:
            continue
        left = rows[left_index]
        right = rows[right_index]
        left_result = getattr(left, row_attribute)
        right_result = getattr(right, row_attribute)
        left_direction = left_result.predicted_direction
        right_direction = right_result.predicted_direction
        if (
            _same_continuous_segment(left, right)
            and right.source_category != "mixed"
            and left_direction not in (None, 0)
            and right_direction not in (None, 0)
            and left_direction != right_direction
        ):
            predicted_turn_count += 1

    return StrategySummary(
        strategy=strategy,
        partition=partition,
        source_category=source_category,
        denominator=denominator,
        model_status=model_status,
        predicted_count=predicted_count,
        direction_match_count=matches,
        direction_mismatch_count=mismatches,
        unknown_count=unknown_count,
        unavailable_count=unavailable_count,
        coverage=(
            predicted_count / denominator
            if denominator and model_status != "unavailable" else None
        ),
        direction_accuracy=(
            matches / denominator
            if denominator and model_status != "unavailable" else None
        ),
        float_magnitude_error_count=len(magnitude_errors),
        float_magnitude_mae=(
            sum(magnitude_errors) / len(magnitude_errors) if magnitude_errors else None
        ),
        demonstrated_pause_count=demonstrated_pause_count,
        demonstrated_turn_count=demonstrated_turn_count,
        predicted_pause_count=predicted_pause_count,
        predicted_turn_count=predicted_turn_count,
        reason_counts=tuple(sorted(reasons.items())),
    )


def _transition(before: int, after: int) -> tuple[str, int, int] | None:
    if before == after:
        return None
    kind = "enter_zero" if after == 0 else "leave_zero" if before == 0 else "reverse"
    return kind, before, after


def _timing_for(
    strategy: StrategyName,
    rows: tuple[TeachComparisonRow, ...],
    status: ModelStatus,
    cancelled: Callable[[], bool] | None,
) -> TimingSummary:
    """Compare adjacent observations without crossing an unverified boundary."""
    attribute = {
        "play_style": "play_style",
        "temporal_imitation": "temporal",
        "fixed_dx_rule": "fixed_dx_rule",
    }[strategy]
    events: list[TimingEvent] = []
    run: list[tuple[int, tuple[str, int, int] | None, tuple[str, int, int] | None]] = []
    comparable = unknown_pairs = 0

    def event(key, state, demo, prediction, wrong=False, different=False):
        kind, before, after = key
        d = rows[demo] if demo is not None else None
        p = rows[prediction] if prediction is not None else None
        return TimingEvent(
            kind, before, after, state,
            d.row_number if d else None, p.row_number if p else None,
            d.timestamp if d else None, p.timestamp if p else None,
            p.timestamp - d.timestamp if d and p else None, wrong, different,
        )

    def flush():
        # Exact and simultaneous conflicting transitions are boundaries for
        # offsets of the same kind. Never pair a conflict with another row.
        demos = {}
        predictions = {}
        epochs = Counter()
        for index, demo, prediction in run:
            if demo is not None and prediction is not None:
                if demo == prediction:
                    events.append(event(demo, "exact", index, index))
                else:
                    same_kind = demo[0] == prediction[0]
                    events.append(event(demo, "missed", index, None, same_kind, not same_kind))
                    events.append(event(prediction, "extra", None, index, same_kind, not same_kind))
                for kind in {demo[0], prediction[0]}:
                    epochs[kind] += 1
                continue
            if demo is not None:
                demos.setdefault((demo, epochs[demo[0]]), []).append(index)
            if prediction is not None:
                predictions.setdefault((prediction, epochs[prediction[0]]), []).append(index)
        for key, indices in demos.items():
            others = predictions.get(key, ())
            paired = others[0] if len(indices) == len(others) == 1 else None
            for index in indices:
                events.append(event(key[0], "missed", index, paired))
        for key, indices in predictions.items():
            others = demos.get(key, ())
            paired = others[0] if len(indices) == len(others) == 1 else None
            for index in indices:
                events.append(event(key[0], "extra", paired, index))
        run.clear()

    for index in range(1, len(rows)):
        _check_cancelled(cancelled)
        left, right = rows[index - 1], rows[index]
        if not _same_continuous_segment(left, right):
            flush()
            continue
        demo = _transition(left.demonstrated_direction, right.demonstrated_direction)
        a = getattr(left, attribute).predicted_direction
        b = getattr(right, attribute).predicted_direction
        if right.source_category == "mixed" or a is None or b is None:
            flush()
            unknown_pairs += 1
            if demo is not None:
                events.append(event(demo, "unknown", index, None))
            continue
        comparable += 1
        run.append((index, demo, _transition(a, b)))
    flush()
    events.sort(key=lambda item: (
        item.prediction_row if item.status == "extra" else item.demonstration_row,
        item.status,
    ))
    counts = Counter(item.status for item in events)
    exact, missed, extra, unknown = (counts[key] for key in ("exact", "missed", "extra", "unknown"))
    return TimingSummary(
        strategy, status, comparable, unknown_pairs,
        exact + missed + unknown, exact + extra, exact, missed, extra, unknown, tuple(events),
    )


def _build_summaries(
    rows: tuple[TeachComparisonRow, ...],
    play_style_status: ModelStatus,
    temporal_status: ModelStatus,
) -> tuple[StrategySummary, ...]:
    all_indices = tuple(range(len(rows)))
    partitions: list[tuple[Partition, str | None, tuple[int, ...]]] = [
        ("all", None, all_indices),
        ("seen", None, tuple(i for i, row in enumerate(rows) if row.seen_in_prior_state)),
        ("unseen", None, tuple(i for i, row in enumerate(rows) if not row.seen_in_prior_state)),
    ]
    partitions.extend(
        ("source", source, tuple(
            i for i, row in enumerate(rows) if row.source_category == source
        ))
        for source in _SOURCE_ORDER
    )
    statuses: dict[StrategyName, ModelStatus] = {
        "play_style": play_style_status,
        "temporal_imitation": temporal_status,
        "fixed_dx_rule": "reference",
    }
    return tuple(
        _summary_for(
            strategy, rows, indices, partition, source, statuses[strategy],
        )
        for strategy in _STRATEGY_ORDER
        for partition, source, indices in partitions
    )


def compare_teach_round(
    state: RoundState,
    outcome: TeachRoundOutcome,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> TeachComparison:
    """Compare old policies against a complete, pending round without appending it.

    Predictions consume only each pending row's timestamp, source, dx, and dy.
    Demonstrated actions are attached and scored only after every prediction is
    complete. Neither the supplied PlayStyle nor TemporalImitation runtime state
    is mutated.
    """
    if cancelled is not None and not callable(cancelled):
        raise ValueError("cancelled must be callable")
    _check_cancelled(cancelled)
    if type(state) is not RoundState:
        raise ValueError("Expected a RoundState")
    if type(outcome) is not TeachRoundOutcome:
        raise ValueError("Expected a TeachRoundOutcome; append plans are not comparable")

    _validate_state(state)
    _validate_outcome(outcome)
    if not outcome.completed:
        raise ValueError("Interrupted Teach rounds cannot be compared")
    if not outcome.rows:
        raise ValueError("A completed Teach round must contain at least one row")
    if len(state.examples) > MAX_TEACH_COMPARISON_ROWS:
        raise ValueError("Existing Teach state exceeds the comparison capacity")
    if len(outcome.rows) > MAX_TEACH_COMPARISON_ROWS:
        raise ValueError("Teach round exceeds the comparison capacity")
    if outcome.base_revision != state.revision:
        raise StaleTeachComparisonError(
            "Teach round was captured against a stale state revision"
        )
    if type(state.revision) is not int or not 0 <= state.revision <= MAX_REVISION:
        raise ValueError("Round state revision is invalid")
    _check_cancelled(cancelled)

    history_rows = tuple(state.play_style.recorded_samples())
    seen_positions = frozenset((row[1], row[2]) for row in history_rows)
    play_style_copy = deepcopy(state.play_style)
    play_style_status: Literal["ready", "unavailable"] = (
        "ready" if play_style_copy.ready else "unavailable"
    )

    temporal_copy = None
    temporal_status: Literal["ready", "unavailable"] = "unavailable"
    if state.temporal_policy is not None:
        try:
            temporal_copy = TemporalImitation.from_dict(
                deepcopy(state.temporal_policy.to_dict())
            )
            temporal_copy.reset()
        except Exception as exc:
            raise ValueError("Historical temporal model cannot be rebuilt") from exc
        temporal_status = "ready"

    _check_cancelled(cancelled)
    raw_rows: list[tuple[float, str, float, float, bool, StrategyResult, StrategyResult, StrategyResult]] = []
    previous_temporal_time: float | None = None
    previous_temporal_source: str | None = None
    temporal_has_observation = False
    segment_starts = frozenset(outcome.segment_starts)

    for row_number, (row, source) in enumerate(
        zip(outcome.rows, outcome.sample_sources), start=1
    ):
        _check_cancelled(cancelled)
        timestamp = float(row[0])
        dx = float(row[1])
        dy = float(row[2])
        seen = (row[1], row[2]) in seen_positions

        if play_style_status == "ready":
            result = play_style_copy.predict_supported_with_reason(dx, dy)
            if type(result) is not tuple or len(result) != 2:
                raise RuntimeError("PlayStyle returned an invalid prediction result")
            play_prediction, play_reason = result
            if type(play_reason) is not str or play_reason not in _PLAY_STYLE_REASONS:
                raise RuntimeError("PlayStyle returned an unsupported reason code")
        else:
            play_prediction, play_reason = None, "untrained"
        if play_reason == "supported":
            if play_prediction is None:
                raise RuntimeError("PlayStyle marked an empty prediction as supported")
        elif play_prediction is not None:
            raise RuntimeError("PlayStyle returned a value with an abstention reason")
        play_result = _strategy_result(
            "play_style", play_style_status, play_prediction, play_reason,
        )

        if temporal_copy is None:
            temporal_result = _strategy_result(
                "temporal_imitation", "unavailable", None, "unavailable_model",
            )
        else:
            elapsed = (
                None if previous_temporal_time is None
                else timestamp - previous_temporal_time
            )
            if elapsed is not None and elapsed < 1e-9:
                raise ValueError("Teach timestamps are too close for temporal comparison")
            if elapsed is not None and (elapsed > MAX_FRAME_GAP
                                        or row_number - 1 in segment_starts):
                temporal_copy.reset()
                temporal_has_observation = False
                temporal_prediction = None
                temporal_reason = "time_gap"
                temporal_context: TemporalContext = "gap_reset"
                if elapsed <= MAX_FRAME_GAP and row_number - 1 in segment_starts:
                    # Prime the new segment without publishing a boundary prediction.
                    temporal_copy.observe(timestamp, dx, dy)
                    temporal_has_observation = True
            else:
                source_changed = (
                    previous_temporal_source is not None
                    and source != previous_temporal_source
                )
                if source_changed:
                    temporal_copy.reset()
                    temporal_has_observation = False
                    temporal_context = "source_reset"
                elif not temporal_has_observation:
                    temporal_context = "first_frame"
                else:
                    temporal_context = "continuous"
                temporal_prediction = temporal_copy.observe(timestamp, dx, dy)
                temporal_reason = "supported" if temporal_prediction is not None else "unknown"
                temporal_has_observation = True
            temporal_result = _strategy_result(
                "temporal_imitation", "ready", temporal_prediction,
                temporal_reason, temporal_context=temporal_context,
            )

        fixed_prediction = choose_action(dx)
        if type(fixed_prediction) is not int or fixed_prediction not in (-1, 0, 1):
            raise RuntimeError("visual_play.choose_action returned an invalid action")
        fixed_result = _strategy_result(
            "fixed_dx_rule", "reference", fixed_prediction, "fixed_rule",
        )
        raw_rows.append((
            timestamp, source, dx, dy, seen,
            play_result, temporal_result, fixed_result,
        ))
        previous_temporal_time = timestamp
        previous_temporal_source = source

    # Labels enter only after all three strategies have produced every prediction.
    _check_cancelled(cancelled)
    comparison_rows: list[TeachComparisonRow] = []
    previous_raw: TeachComparisonRow | None = None
    for row_number, (raw, original) in enumerate(zip(raw_rows, outcome.rows), start=1):
        timestamp, source, dx, dy, seen, play, temporal, fixed = raw
        action = original[3]
        direction = _direction(action)
        contiguous = (
            previous_raw is not None
            and row_number - 1 not in segment_starts
            and source != "mixed"
            and source == previous_raw.source_category
            and 0 < timestamp - previous_raw.timestamp <= MAX_FRAME_GAP
        )
        previous_action_direction = (
            previous_raw.demonstrated_direction
            if previous_raw is not None and contiguous and not previous_raw.is_zero_action
            else None
        )
        if not contiguous:
            last_nonzero_direction = None
        else:
            last_nonzero_direction = (
                previous_raw.demonstrated_direction
                if previous_raw is not None and not previous_raw.is_zero_action
                else None
            )
        turn = (
            previous_action_direction is not None
            and direction != 0
            and previous_action_direction != direction
        )
        labeled = TeachComparisonRow(
            row_number=row_number,
            timestamp=timestamp,
            source_category=source,
            dx=dx,
            dy=dy,
            seen_in_prior_state=seen,
            demonstrated_action=action,
            demonstrated_direction=direction,
            last_nonzero_demonstrated_direction=last_nonzero_direction,
            is_zero_action=(direction == 0),
            demonstrated_turn=turn,
            play_style=_with_label(play, action),
            temporal=_with_label(temporal, action),
            fixed_dx_rule=_with_label(fixed, action),
            segment_start=(row_number == 1 or row_number - 1 in segment_starts),
        )
        comparison_rows.append(labeled)
        previous_raw = labeled

    rows = tuple(comparison_rows)
    summaries = _build_summaries(rows, play_style_status, temporal_status)
    timing = tuple(
        _timing_for(strategy, rows, status, cancelled)
        for strategy, status in (
            ("play_style", play_style_status),
            ("temporal_imitation", temporal_status),
            ("fixed_dx_rule", "reference"),
        )
    )
    _check_cancelled(cancelled)
    return TeachComparison(
        schema=TEACH_COMPARISON_SCHEMA,
        state_revision=state.revision,
        round_id=outcome.round_id,
        row_count=len(rows),
        play_style_status=play_style_status,
        temporal_status=temporal_status,
        rows=rows,
        summaries=summaries,
        timing=timing,
    )
