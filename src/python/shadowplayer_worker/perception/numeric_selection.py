"""Build an independent numeric selection preview. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import hmac
import json
import re
import secrets

from shadowplayer_worker.learning.learning_comparison import validate_comparison_dataset
from shadowplayer_worker.learning.learning_package import load_learning_project_bytes, prepare_package_preview
from shadowplayer_worker.learning.learning_review import aggregate_source_categories, review_provenance_for_export
from shadowplayer_worker.learning.play_style import PlayStyle


_ID = re.compile(r"sample-([0-9]{4})", re.ASCII)
_SUPPLEMENT_ID = re.compile(r"teach-round-([1-9][0-9]*)-sample-([0-9]{4})", re.ASCII)
_SOURCES = (
    "manual_keyboard", "manual_pointer", "manual_game_controller",
    "built_in_practice", "reviewed_ai_annotation",
)


@dataclass(frozen=True, slots=True)
class NumericSelection:
    """A frozen preview and a single prediction check for the selected copy."""

    package: object
    selected_count: int
    total_count: int
    source_counts: tuple[tuple[str, int], ...]
    prediction: tuple[int | float | None, str]
    reloaded_prediction: tuple[int | float | None, str]
    review_fields: tuple | None = None
    duration_seconds: float = 0.0


def _valid_id(value):
    if type(value) is not str or len(value) > 256:
        return False
    match = _ID.fullmatch(value) or _SUPPLEMENT_ID.fullmatch(value)
    return match is not None and 1 <= int(match.group(match.lastindex)) <= PlayStyle.CAPACITY


def comparison_id_map(examples):
    """Map verified local IDs to bounded comparison IDs without changing the ledger."""
    if type(examples) not in (tuple, list) or len(examples) > PlayStyle.CAPACITY:
        raise ValueError("The local review list exceeds the comparison limit.")
    ids = tuple(getattr(item, "example_id", None) for item in examples)
    if any(not _valid_id(value) for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("The local review list has invalid or duplicate identifiers.")
    reserved = {value for value in ids if _ID.fullmatch(value)}
    available = (f"sample-{number:04d}" for number in range(1, PlayStyle.CAPACITY + 1)
                 if f"sample-{number:04d}" not in reserved)
    return tuple((value, value if _ID.fullmatch(value) else next(available)) for value in ids)


def numeric_comparison_identity(examples):
    """Identify ordered numeric rows and comparison provenance without retaining them.

    Temporal mapping and model quality do not affect the numeric comparison.
    OpenAI-Codex
    """
    if type(examples) not in (tuple, list) or not 1 <= len(examples) <= PlayStyle.CAPACITY:
        raise ValueError("The numeric comparison rows cannot be verified.")
    try:
        examples = tuple(examples)
        if any(not _valid_id(item.example_id) or type(item.row) is not tuple for item in examples):
            raise ValueError("Invalid numeric comparison rows.")
        rows = tuple(item.row for item in examples)
        sources = tuple(item.source_category for item in examples)
        numeric_examples = tuple(replace(item, temporal_order=None, temporal_segment=None)
                                 for item in examples)
        review_provenance_for_export(rows, rows, numeric_examples, sample_sources=sources)
        digest = hashlib.sha256()
        for item in numeric_examples:
            timestamp, dx, dy, action = item.row
            fields = (item.example_id, float(timestamp).hex(), float(dx).hex(), float(dy).hex(),
                      type(action).__name__, float(action).hex(), item.source_category,
                      item.round_completed, item.ai_mode)
            digest.update(json.dumps(fields, ensure_ascii=True, separators=(",", ":")).encode("ascii"))
            digest.update(b"\n")
        return digest.hexdigest()
    except (AttributeError, TypeError, OverflowError) as exc:
        raise ValueError("The numeric comparison rows cannot be verified.") from exc


@dataclass(frozen=True, slots=True)
class ComparisonHoldout:
    """Session-only comparison identity and keyed holdout position digests."""

    identity: str = field(repr=False)
    selected_ids: tuple[str, ...] = field(repr=False)
    key: bytes = field(repr=False)
    positions: frozenset[bytes] = field(repr=False)
    seal: bytes = field(repr=False)


def _holdout_seal(key, identity, selected_ids, positions):
    payload = json.dumps((identity, selected_ids, sorted(value.hex() for value in positions)),
                         ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hmac.digest(key, b"holdout:" + payload, "sha256")


def _position_digest(key, row):
    # Numeric equality includes both signs of zero and equivalent int values.
    values = tuple(0.0 if float(value) == 0 else float(value) for value in row[1:3])
    message = "|".join(value.hex() for value in values).encode("ascii")
    return hmac.digest(key, message, "sha256")


def make_comparison_holdout(examples, selected_ids):
    """Keep only a session key, numeric identity and keyed holdout positions."""
    identity = numeric_comparison_identity(examples)
    if type(selected_ids) not in (tuple, list) or not 1 <= len(selected_ids) <= PlayStyle.CAPACITY:
        raise ValueError("The comparison holdout cannot be verified.")
    selected_ids = tuple(selected_ids)
    if (any(not _valid_id(value) for value in selected_ids)
            or len(set(selected_ids)) != len(selected_ids)):
        raise ValueError("The comparison holdout cannot be verified.")
    by_id = {item.example_id: item for item in examples}
    if not set(selected_ids) <= by_id.keys():
        raise ValueError("The comparison holdout cannot be verified.")
    key = secrets.token_bytes(32)
    positions = frozenset(_position_digest(key, by_id[value].row) for value in selected_ids)
    return ComparisonHoldout(identity, selected_ids, key, positions,
                             _holdout_seal(key, identity, selected_ids, positions))


def make_comparison_holdout_from_dataset(dataset):
    """Keep only keyed positions from a validated comparison, including loaded sets."""
    validate_comparison_dataset(dataset)
    rows = dataset.human_holdout_rows
    if not 1 <= len(rows) <= PlayStyle.CAPACITY:
        raise ValueError("The comparison has no verifiable human holdout.")
    key = secrets.token_bytes(32)
    positions = frozenset(_position_digest(key, item.row) for item in rows)
    identity = hmac.digest(key, b"comparison-positions:" + b"".join(sorted(positions)), "sha256").hex()
    return ComparisonHoldout(identity, (), key, positions, _holdout_seal(key, identity, (), positions))


def comparison_holdout_for_selection(examples, snapshot):
    """Exclude current rows at the last comparison's holdout positions."""
    if snapshot is None:
        return ()
    message = ("The previous comparison cannot be checked against the current numeric rows. "
               "Select current holdout rows and run Compare selected human holdout again.")
    if (type(snapshot) is not ComparisonHoldout or type(snapshot.identity) is not str
            or re.fullmatch(r"[0-9a-f]{64}", snapshot.identity, re.ASCII) is None
            or type(snapshot.key) is not bytes or len(snapshot.key) != 32
            or type(snapshot.seal) is not bytes or len(snapshot.seal) != 32
            or type(snapshot.positions) is not frozenset or not snapshot.positions
            or len(snapshot.positions) > PlayStyle.CAPACITY
            or any(type(value) is not bytes or len(value) != 32 for value in snapshot.positions)
            or type(snapshot.selected_ids) is not tuple
            or len(snapshot.selected_ids) > PlayStyle.CAPACITY
            or (snapshot.selected_ids and len(snapshot.positions) > len(snapshot.selected_ids))
            or any(not _valid_id(value) for value in snapshot.selected_ids)
            or len(set(snapshot.selected_ids)) != len(snapshot.selected_ids)
            or not hmac.compare_digest(snapshot.seal, _holdout_seal(
                snapshot.key, snapshot.identity, snapshot.selected_ids, snapshot.positions))):
        raise ValueError(message)
    try:
        numeric_comparison_identity(examples)
        # IDs can be reused or shared positions can occur in any dataset.
        return tuple(item.example_id for item in examples
                     if _position_digest(snapshot.key, item.row) in snapshot.positions)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(message) from exc


def _same_prediction(first, second):
    return (type(first[0]) is type(second[0]) and first == second)


def prepare_numeric_selection(policy, examples, selected_ids, *, excluded_ids=(), include_review=False):
    """Validate the live ledger and rebuild only the selected rows in original order.

    The copy has no temporal model, visual projects or operation log. Version 5
    preserves per-row source categories. Version 8 optionally preserves the
    original round status and AI mode for selected rows.
    OpenAI-Codex
    """
    if type(include_review) is not bool:
        raise ValueError("Choose whether to include original round status and AI mode.")
    if type(policy) is not PlayStyle or policy.ready is not True:
        raise ValueError("Train the current PlayStyle before selecting examples.")
    if any(type(values) not in (tuple, list) or len(values) > PlayStyle.CAPACITY
           for values in (examples, selected_ids, excluded_ids)):
        raise ValueError("The example selection must be a bounded list.")
    examples, selected_ids, excluded_ids = tuple(examples), tuple(selected_ids), tuple(excluded_ids)
    if not selected_ids or any(not _valid_id(value) for value in selected_ids + excluded_ids):
        raise ValueError("Select valid current example IDs.")
    selected, excluded = set(selected_ids), set(excluded_ids)
    if len(selected) != len(selected_ids) or len(excluded) != len(excluded_ids):
        raise ValueError("Duplicate example IDs cannot be exported.")
    if selected.intersection(excluded):
        raise ValueError("The selection includes comparison holdout examples. Deselect them first.")
    try:
        sources = tuple(item.source_category for item in examples)
        ids = tuple(item.example_id for item in examples)
        if any(type(item.row) is not tuple for item in examples):
            raise ValueError("Review rows must be immutable tuples.")
        if (any(not _valid_id(value) for value in ids) or len(set(ids)) != len(ids)
                or not selected <= set(ids) or not excluded <= set(ids)):
            raise ValueError("The example IDs do not match the current review ledger.")
        temporal = sorted(
            ((item.temporal_order, index, item.temporal_segment)
             for index, item in enumerate(examples) if item.temporal_order is not None),
            key=lambda entry: entry[0],
        )
        indices = tuple(index for _order, index, _segment in temporal)
        segments = tuple(segment for _order, _index, segment in temporal)
        review_fields = review_provenance_for_export(
            policy.recorded_samples(), policy.trained_samples(), examples,
            sample_sources=sources, temporal_indices=indices, temporal_segments=segments,
        )
    except (AttributeError, TypeError, OverflowError) as exc:
        raise ValueError("The current training and review rows could not be verified.") from exc
    chosen = tuple(item for item in examples if item.example_id in selected)
    if any(item.source_category not in _SOURCES for item in chosen):
        raise ValueError("A selected example has unknown or mixed provenance. Select verified rows only.")
    holdout_positions = {item.row[1:3] for item in examples if item.example_id in excluded}
    if any(item.row[1:3] in holdout_positions for item in chosen):
        raise ValueError("A selected position overlaps the comparison holdout. Deselect it first.")
    candidate = PlayStyle()
    origin = chosen[0].row[0]
    for item in chosen:
        timestamp, dx, dy, action = item.row
        candidate.record(timestamp - origin, dx, dy, action)
    if not candidate.train():
        raise ValueError("The selection needs at least 12 examples and two distinct actions.")
    chosen_sources = tuple(item.source_category for item in chosen)
    package = prepare_package_preview(
        candidate, source_category=aggregate_source_categories(chosen_sources),
        consent_scope="this_local_export_only", sample_sources=chosen_sources,
    )
    selected_fields = None
    if include_review:
        from shadowplayer_worker.learning.learning_package import prepare_review_provenance_preview
        selected_fields = tuple(value for item, value in zip(examples, review_fields)
                                if item.example_id in selected)
        selected_examples = tuple(
            replace(item, row=row, temporal_order=None, temporal_segment=None,
                    round_completed=completed, ai_mode=mode)
            for item, row, (completed, mode) in zip(chosen, candidate.recorded_samples(), selected_fields)
        )
        package = prepare_review_provenance_preview(package, selected_examples)
    reloaded = load_learning_project_bytes(package.data)
    if getattr(reloaded, "review_provenance", None) != selected_fields:
        raise ValueError("The reloaded review status did not match the selected rows.")
    restored_rows = reloaded.trained_samples()
    candidate_rows = candidate.trained_samples()
    if (getattr(reloaded, "sample_sources", None) != chosen_sources
            or restored_rows != candidate_rows
            or tuple(type(row[3]) for row in restored_rows) != tuple(type(row[3]) for row in candidate_rows)):
        raise ValueError("The reloaded copy did not match the selected rows.")
    dx, dy = chosen[0].row[1:3]
    prediction = candidate.predict_supported_with_reason(dx, dy)
    reloaded_prediction = reloaded.model.predict_supported_with_reason(dx, dy)
    if not _same_prediction(prediction, reloaded_prediction):
        raise ValueError("The reloaded prediction did not match the preview.")
    counts = tuple((source, chosen_sources.count(source)) for source in _SOURCES
                   if source in chosen_sources)
    return NumericSelection(package, len(chosen), len(examples), counts,
                            prediction, reloaded_prediction, selected_fields,
                            candidate.recorded_samples()[-1][0])


# OpenAI-Codex_SourceCode02: translate preview templates before inserting package facts.
def format_numeric_selection_preview(selection, *, translate=None,
                                     include_integrity_details=True):
    """Describe the frozen copy, optionally leaving integrity details to the caller."""
    def render(template, *values):
        if translate is not None:
            template = translate(template)
        return template.format(*values)

    package = selection.package
    sources = ", ".join(f"{source.replace('_', ' ')} {count}"
                        for source, count in selection.source_counts)
    action, reason = selection.reloaded_prediction
    prediction = render("Unknown") if action is None else f"{type(action).__name__} {action}"
    lines = [
        render("Export {0} of {1} numeric examples as a separate PlayStyle copy.",
               selection.selected_count, selection.total_count),
        render("Sources {0}.", sources),
        render("The active model and strategy stay unchanged. No Temporal model, visual projects, "
               "logs or unselected rows are included."),
    ]
    fields = selection.review_fields
    if fields is None:
        lines.append(render("This selection may contain part of a round. "
                            "Round status and AI mode are not stored in this ZIP."))
    else:
        lines.extend((
            render("Status describes the original round, which may be only partly selected."),
            render("Non-AI round status among {0} selected rows: completed {1}, interrupted {2}, "
                   "not recorded {3}.",
                   len(fields), sum(c is True for c, m in fields),
                   sum(c is False for c, m in fields),
                   sum(c is None and m is None for c, m in fields)),
            render("Reviewed AI among {0} selected rows: local {1}, cloud {2}, not recorded {3}.",
                   len(fields), sum(m == "local" for c, m in fields),
                   sum(m == "cloud" for c, m in fields), sum(m == "unknown" for c, m in fields)),
            render("Relative time runs from 0 to {0} seconds. This does not establish "
                   "a complete selected round.", selection.duration_seconds),
        ))
    lines.append(render("First selected position prediction after reload {0} ({1}). "
                        "The copy matched before saving.", prediction, reason))
    version = package.manifest["version"]
    if not include_integrity_details:
        lines.append(render("ZIP v{0} · {1} bytes", version, package.size_bytes))
        return "\n".join(lines)
    lines.extend((
        render("ZIP v{0} · {1} bytes · SHA-256 {2}", version, package.size_bytes, package.sha256),
        render("ZIP entries"),
        "\n".join(render("{0} · {1} bytes · SHA-256 {2}", entry.name, entry.size_bytes, entry.sha256)
                  for entry in package.entries),
    ))
    return "\n".join(lines)
