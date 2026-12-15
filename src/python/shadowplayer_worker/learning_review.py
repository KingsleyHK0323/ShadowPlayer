"""Transactional review helpers for local demonstration rows. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite

if __package__:
    from .play_style import PlayStyle
    from .temporal_imitation import TemporalImitation
else:
    from play_style import PlayStyle
    from temporal_imitation import TemporalImitation


SOURCE_CATEGORIES = frozenset({
    "manual_keyboard", "manual_pointer", "manual_game_controller",
    "built_in_practice", "reviewed_ai_annotation", "mixed", "unknown",
})


@dataclass(frozen=True, slots=True)
class ReviewedExample:
    """One numeric training row with explicit local provenance."""

    example_id: str
    row: tuple[float, float, float, int | float]
    source_category: str
    temporal_order: int | None = None
    temporal_segment: int | None = None
    round_completed: bool | None = None
    ai_mode: str | None = None


@dataclass(frozen=True, slots=True)
class RebuiltModels:
    play_style: PlayStyle
    temporal: TemporalImitation | None
    examples: tuple[ReviewedExample, ...]


def aggregate_source_categories(categories):
    values = tuple(categories)
    if any(type(value) is not str or value not in SOURCE_CATEGORIES for value in values):
        raise ValueError("Invalid demonstration source category")
    if not values or "unknown" in values:
        return "unknown"
    if len(set(values)) == 1:
        return values[0]
    return "mixed"


def _review_row(row):
    """Match PlayStyle's coordinate representation without losing integer precision."""
    row = tuple(row)
    if len(row) != 4:
        raise ValueError("A reviewed example must contain four numeric values")
    coordinates = []
    for value in row[:3]:
        if type(value) not in (int, float):
            raise ValueError("Invalid reviewed coordinates")
        try:
            number = float(value)
        except OverflowError as exc:
            raise ValueError("Invalid reviewed coordinates") from exc
        if not isfinite(number) or (type(value) is int and int(number) != value):
            raise ValueError("Reviewed coordinates must be finite and exactly representable")
        coordinates.append(number)
    if coordinates[2] < 0:
        raise ValueError("Vertical distance must be nonnegative")
    return (*coordinates, row[3])


def examples_from_rows(rows, source_category, temporal_indices=(), temporal_segments=(),
                       *, round_completed=None):
    rows = tuple(_review_row(row) for row in rows)
    if type(source_category) is str:
        source_categories = (source_category,) * len(rows)
    elif type(source_category) in (tuple, list) and len(source_category) == len(rows):
        source_categories = tuple(source_category)
    else:
        raise ValueError("Sample source categories must match the row count")
    if any(type(value) is not str or value not in SOURCE_CATEGORIES
           for value in source_categories):
        raise ValueError("Invalid demonstration source category")
    if round_completed is not None and type(round_completed) is not bool:
        raise ValueError("Teach round completion must be true, false or unknown")
    indices = tuple(temporal_indices)
    segments = tuple(temporal_segments)
    if len(set(indices)) != len(indices) or any(
            type(index) is not int or not 0 <= index < len(rows) for index in indices):
        raise ValueError("Invalid temporal sample mapping")
    if segments and len(segments) != len(indices):
        raise ValueError("Temporal segments do not match their rows")
    temporal_order = {index: order for order, index in enumerate(indices)}
    temporal_segment = {
        index: segments[order] if segments else 0
        for order, index in enumerate(indices)
    }
    result = []
    for index, row in enumerate(rows):
        if len(row) != 4:
            raise ValueError("A reviewed example must contain four numeric values")
        result.append(ReviewedExample(
            f"sample-{index + 1:04d}", row, source_categories[index],
            # Each row keeps its own source; old packages therefore remain unknown.
            temporal_order.get(index), temporal_segment.get(index),
            round_completed,
            "unknown" if source_categories[index] == "reviewed_ai_annotation" else None,
        ))
    return tuple(result)


def review_provenance_for_export(recorded, trained, examples, *, sample_sources,
                                 temporal_indices=(), temporal_segments=()):
    """Validate the ordered local review ledger and return only the two optional fields.

    OpenAI-Codex
    """
    if any(type(values) not in (tuple, list) or len(values) > PlayStyle.CAPACITY
           for values in (recorded, trained, examples, sample_sources,
                          temporal_indices, temporal_segments)):
        raise ValueError("Review inputs must be bounded sequences")
    recorded, trained, examples = tuple(recorded), tuple(trained), tuple(examples)
    sources = tuple(sample_sources)
    indices, segments = tuple(temporal_indices), tuple(temporal_segments)
    if (not recorded or len(recorded) > PlayStyle.CAPACITY
            or not len(recorded) == len(trained) == len(examples) == len(sources)
            or len(indices) != len(segments)
            or any(type(i) is not int or not 0 <= i < len(recorded) for i in indices)
            or tuple(sorted(set(indices))) != indices
            or any(type(s) is not int or s < 0 for s in segments)):
        raise ValueError("Review rows and temporal mapping must align")
    temporal = {index: (order, segments[order]) for order, index in enumerate(indices)}
    ids = set()
    result = []
    for index, (original, frozen, item, source) in enumerate(zip(recorded, trained, examples, sources)):
        if type(item) is not ReviewedExample or type(source) is not str or source not in SOURCE_CATEGORIES:
            raise ValueError("Invalid reviewed source")
        if (type(item.example_id) is not str or not item.example_id
                or item.example_id in ids or type(item.source_category) is not str
                or item.source_category != source):
            raise ValueError("Review identity or source does not align")
        ids.add(item.example_id)
        rows = (original, frozen, item.row)
        if any(type(row) not in (tuple, list) or len(row) != 4 for row in rows):
            raise ValueError("Invalid reviewed row")
        normalized = tuple(_review_row(row)[:3] for row in rows)
        if len(set(normalized)) != 1:
            raise ValueError("Review coordinates do not align")
        actions = tuple(row[3] for row in rows)
        if (type(actions[0]) not in (int, float)
                or any(type(action) is not type(actions[0]) for action in actions)
                or not -1 <= actions[0] <= 1 or not all(action == actions[0] for action in actions)):
            raise ValueError("Review actions do not align")
        expected = temporal.get(index, (None, None))
        actual = (item.temporal_order, item.temporal_segment)
        if (any(type(value) is not int for value in actual if value is not None)
                or actual != expected):
            raise ValueError("Review temporal mapping does not align")
        completed, mode = item.round_completed, item.ai_mode
        if completed is not None and type(completed) is not bool:
            raise ValueError("Invalid round completion")
        if source == "reviewed_ai_annotation":
            if completed is not None or (mode is not None and
                    (type(mode) is not str or mode not in ("local", "cloud", "unknown"))):
                raise ValueError("Invalid AI review provenance")
            mode = mode or "unknown"
        elif mode is not None:
            raise ValueError("Only AI annotations can have an AI mode")
        result.append((completed, mode))
    return validate_review_provenance(result, sources)


def validate_review_provenance(fields, sources):
    """Validate positional completion and AI-mode fields against existing sources."""
    if (type(fields) not in (tuple, list) or type(sources) not in (tuple, list)
            or not fields or len(fields) != len(sources) or len(fields) > PlayStyle.CAPACITY):
        raise ValueError("Review provenance must match the source rows")
    result = []
    for field, source in zip(fields, sources):
        if (type(source) is not str or source not in SOURCE_CATEGORIES
                or type(field) not in (tuple, list) or len(field) != 2):
            raise ValueError("Invalid review provenance")
        completed, mode = field
        if completed is not None and type(completed) is not bool:
            raise ValueError("Invalid round completion")
        if source == "reviewed_ai_annotation":
            if completed is not None or type(mode) is not str or mode not in ("local", "cloud", "unknown"):
                raise ValueError("Invalid AI review provenance")
        elif mode is not None:
            raise ValueError("Only AI annotations can have an AI mode")
        result.append((completed, mode))
    return tuple(result)


def append_reviewed_ai_example(examples, row, *, ai_mode=None):
    examples = tuple(examples)
    if len(row) != 4:
        raise ValueError("An AI annotation must contain one numeric action row")
    if ai_mode is None:
        ai_mode = "unknown"
    if type(ai_mode) is not str or ai_mode not in ("local", "cloud", "unknown"):
        raise ValueError("An AI annotation mode must be local, cloud or unknown")
    next_id = 1
    used = {item.example_id for item in examples}
    while f"sample-{next_id:04d}" in used:
        next_id += 1
    return examples + (ReviewedExample(
        f"sample-{next_id:04d}", _review_row(row), "reviewed_ai_annotation", None, None,
        None, ai_mode,
    ),)


def can_append_reviewed_ai_example(play_style, examples):
    """Prevent silent deque rollover from invalidating the reviewed sample mapping."""
    count = getattr(play_style, "sample_count", None)
    return (type(count) is int and count == len(tuple(examples))
            and count < play_style.CAPACITY)


def rebuild_after_removal(examples, selected_ids, *, current_play_style,
                          current_temporal=None):
    """Build both replacement policies before callers confirm and swap any state."""
    examples = tuple(examples)
    selected = frozenset(selected_ids)
    if not selected or any(type(value) is not str for value in selected):
        raise ValueError("Select at least one example to remove")
    existing_ids = {item.example_id for item in examples}
    if not selected <= existing_ids:
        raise ValueError("The selected example list changed; no model was updated")
    removed = tuple(item for item in examples if item.example_id in selected)
    ai_only_retraction = bool(removed) and all(
        item.source_category == "reviewed_ai_annotation" for item in removed
    )
    remaining = tuple(item for item in examples if item.example_id not in selected)
    if not remaining:
        if current_play_style.ready and not ai_only_retraction:
            raise ValueError("At least 12 valid examples are required to retrain the frozen model")
        return RebuiltModels(PlayStyle(), None, ())

    origin = remaining[0].row[0]
    remaining = tuple(ReviewedExample(
        item.example_id,
        (item.row[0] - origin, *item.row[1:]),
        item.source_category,
        item.temporal_order,
        item.temporal_segment,
        item.round_completed,
        item.ai_mode,
    ) for item in remaining)
    rows = [item.row for item in remaining]
    play_style = PlayStyle()
    for timestamp, dx, dy, action in rows:
        play_style.record(timestamp, dx, dy, action)
    trained = play_style.train()
    if not trained and current_play_style.ready and not ai_only_retraction:
        raise ValueError("The remaining examples cannot retrain the local PlayStyle model")
    # Event-level counters cannot be recomputed from action rows after deletion.
    play_style.teach_quality = None

    temporal_rows = sorted(
        (item for item in remaining if item.temporal_order is not None),
        key=lambda item: item.temporal_order,
    )
    temporal = None
    if temporal_rows:
        segment_ids = []
        segment = -1
        previous = None
        for item in temporal_rows:
            if (previous is None
                    or item.temporal_order != previous.temporal_order + 1
                    or item.temporal_segment != previous.temporal_segment):
                segment += 1
            segment_ids.append(segment)
            previous = item
        # Derive boundaries from the original orders before publishing new orders.
        temporal_mapping = {
            item.example_id: (order, segment_ids[order])
            for order, item in enumerate(temporal_rows)
        }
        temporal_origin = temporal_rows[0].row[0]
        captured = [
            (item.row[0] - temporal_origin, item.row[1], item.row[2], item.row[3])
            for item in temporal_rows
        ]
        temporal = TemporalImitation.fit(captured, segment_ids)
        if len(temporal.to_dict()["samples"]) != len(temporal_rows):
            raise ValueError("Temporal rows could not be aligned after removal")
        remaining = tuple(
            replace(item, temporal_order=temporal_mapping[item.example_id][0],
                    temporal_segment=temporal_mapping[item.example_id][1])
            if item.example_id in temporal_mapping else item
            for item in remaining
        )
    elif current_temporal is not None:
        # Removing the final temporal example is a valid revocation, not a stale fallback.
        temporal = None
    return RebuiltModels(play_style, temporal, remaining)
