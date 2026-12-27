"""Track which in-memory learning content a ZIP actually saved. OpenAI-Codex_SourceCode04."""

from dataclasses import dataclass, replace
from math import isfinite
import re

from shadowplayer_worker.learning.learning_package import QUALITY_FIELDS, _quality
from shadowplayer_worker.learning.learning_review import validate_review_provenance
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import ALGORITHM, SCHEMA


_SHA256 = re.compile(r"[0-9a-f]{64}")
_TRAINING_LIMIT = PlayStyle.CAPACITY
_HISTORY_LIMIT = 4
_TEMPORAL_PARAMETERS = (
    "horizon_index", "polarity", "lo", "hi", "median_dt",
    "training_accuracy", "max_abs_vx", "sample_count",
)


def _is_digest(value):
    return type(value) is str and _SHA256.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class LearningFingerprint:
    """Only content digests and counts. Ready means the PlayStyle rows align for export."""

    count: int
    ready: bool
    core: str
    review: str | None
    temporal: str | None

    def __post_init__(self):
        if type(self.count) is not int or not 1 <= self.count <= _TRAINING_LIMIT:
            raise ValueError("Learning fingerprint has an invalid row count")
        if type(self.ready) is not bool or not _is_digest(self.core):
            raise ValueError("Learning fingerprint has invalid core state")
        if any(value is not None and not _is_digest(value)
               for value in (self.review, self.temporal)):
            raise ValueError("Learning fingerprint has an invalid optional digest")


def _bounded(values):
    if type(values) not in (tuple, list) or len(values) > _TRAINING_LIMIT:
        raise ValueError("Learning rows must be a bounded ordered sequence")
    return values


def _finite(value):
    if type(value) not in (int, float):
        raise ValueError("Learning coordinates or parameters must be numeric")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError("Learning coordinates or parameters must be finite") from error
    if not isfinite(number) or (type(value) is int and int(number) != value):
        raise ValueError("Learning coordinates or parameters must be exactly representable")
    return number


def _row(row):
    if type(row) not in (tuple, list) or len(row) != 4:
        raise ValueError("A learning row must have four numeric fields")
    timestamp, dx, dy = (_finite(value) for value in row[:3])
    action = row[3]
    if timestamp < 0 or dy < 0 or type(action) not in (int, float) or not -1 <= action <= 1:
        raise ValueError("Learning row is outside its numeric bounds")
    return timestamp, dx, dy, action


def _rows(values):
    rows = tuple(_row(row) for row in _bounded(values))
    if any(first[0] > second[0] for first, second in zip(rows, rows[1:])):
        raise ValueError("Learning row timestamps must be ordered")
    return rows


def _same_row(first, second):
    return first == second and type(first[3]) is type(second[3])


def _temporal_content(policy, recorded, sources, examples):
    """Project the checkpoint and its ZIP row mapping without fitting a model."""
    checkpoint = policy.to_dict()
    if (type(checkpoint) is not dict or len(checkpoint) != 5
            or set(checkpoint) != {"schema", "algorithm", "samples", "segments", "model"}
            or type(checkpoint["schema"]) is not str or checkpoint["schema"] != SCHEMA
            or type(checkpoint["algorithm"]) is not str or checkpoint["algorithm"] != ALGORITHM):
        raise ValueError("Unsupported temporal checkpoint")
    rows = _rows(checkpoint["samples"])
    segments = tuple(_bounded(checkpoint["segments"]))
    if (not rows or len(rows) != len(segments)
            or any(type(segment) is not int or not 0 <= segment <= 2_147_483_647 for segment in segments)
            or any(first[0] >= second[0] for first, second in zip(rows, rows[1:]))
            or any(first > second for first, second in zip(segments, segments[1:]))):
        raise ValueError("Invalid temporal checkpoint rows or segments")

    model = checkpoint["model"]
    if (type(model) is not dict or len(model) != len(_TEMPORAL_PARAMETERS) + 1
            or set(model) != {*_TEMPORAL_PARAMETERS, "supported_actions"}):
        raise ValueError("Invalid temporal checkpoint parameters")
    parameters = tuple(model[key] for key in _TEMPORAL_PARAMETERS)
    for value in parameters:
        _finite(value)
    actions = model["supported_actions"]
    if (type(actions) is not list or not 2 <= len(actions) <= 3
            or any(type(action) is not int or action not in (-1, 0, 1) for action in actions)
            or actions != sorted(set(actions))
            or type(model["sample_count"]) is not int or model["sample_count"] != len(rows)):
        raise ValueError("Invalid temporal checkpoint model summary")

    mapping = tuple(
        (index, example.temporal_order, example.temporal_segment)
        for index, example in enumerate(examples)
        if example.temporal_order is not None or example.temporal_segment is not None
    )
    if len(mapping) != len(rows):
        raise ValueError("Temporal checkpoint does not match the reviewed rows")
    origin = recorded[mapping[0][0]][0]
    for order, ((index, example_order, segment), row) in enumerate(zip(mapping, rows)):
        timestamp, dx, dy, action = recorded[index]
        if (type(example_order) is not int or example_order != order
                or type(segment) is not int or segment != segments[order]
                or sources[index] in ("reviewed_ai_annotation", "unknown")
                or type(action) is not int or not _same_row(row, (timestamp - origin, dx, dy, action))):
            raise ValueError("Temporal checkpoint is out of alignment")
    return SCHEMA, ALGORITHM, rows, segments, parameters, tuple(actions), tuple(item[0] for item in mapping)


def learning_fingerprint(
    model, review_examples, temporal_policy, *, snapshot_rows, digest,
) -> LearningFingerprint | None:
    """Hash ordered export content with the application's typed digest.

    The source ledger may still be empty while Teach is recording. Such rows
    have a distinct core and cannot be acknowledged as an export.
    """
    if model is None:
        if review_examples or temporal_policy is not None:
            raise ValueError("Learning metadata has no model")
        return None
    trained_ready, recorded, trained = snapshot_rows(model)
    recorded, trained = _rows(recorded), _rows(trained)
    examples = _bounded(review_examples)
    if type(trained_ready) is not bool or trained_ready != bool(trained):
        raise ValueError("Inconsistent learning readiness")
    if not recorded:
        if trained or examples or temporal_policy is not None:
            raise ValueError("Learning metadata has no recorded rows")
        return None

    if examples and (len(examples) != len(recorded) or not all(
        _same_row(row, _row(example.row)) for row, example in zip(recorded, examples)
    )):
        raise ValueError("Reviewed rows do not align with the recorded samples")
    sources = tuple(example.source_category for example in examples)
    review_fields = []
    for source, example in zip(sources, examples):
        mode = example.ai_mode
        if source == "reviewed_ai_annotation" and mode is None:
            mode = "unknown"
        review_fields.append((example.round_completed, mode))
    if review_fields:
        review_fields = validate_review_provenance(review_fields, sources)
    has_review = any(completed is not None or mode in ("local", "cloud")
                     for completed, mode in review_fields)

    quality = getattr(model, "teach_quality", None)
    if quality is not None:
        if type(quality) is not dict or len(quality) != len(QUALITY_FIELDS):
            raise ValueError("Invalid Teach quality summary")
        quality = _quality(quality)

    ready = trained_ready and bool(examples) and len(recorded) == len(trained) and all(
        _same_row(row, fitted) for row, fitted in zip(recorded, trained)
    )
    core = digest(("learning-core", trained_ready, recorded, trained, sources, quality))
    review = digest(("learning-review", review_fields)) if has_review else None
    temporal = None
    if temporal_policy is not None:
        temporal = digest(("learning-temporal", _temporal_content(temporal_policy, recorded, sources, examples)))
    if has_review and not _is_digest(review):
        raise ValueError("Learning review digest is invalid")
    if temporal_policy is not None and not _is_digest(temporal):
        raise ValueError("Temporal checkpoint digest is invalid")
    return LearningFingerprint(len(recorded), ready, core, review, temporal)


def _check_fingerprint(fingerprint):
    if fingerprint is not None and type(fingerprint) is not LearningFingerprint:
        raise ValueError("Expected a learning fingerprint or no demonstration")


class LearningSaveHistory:
    """Keep four recent acknowledgements, containing no models or row data."""

    __slots__ = ("_saved",)

    def __init__(self):
        self._saved = ()

    def observe_load(self, fingerprint):
        """A new project replaces the history and acknowledges its imported content."""
        _check_fingerprint(fingerprint)
        self._saved = () if fingerprint is None else (fingerprint,)

    def observe_export(self, fingerprint, *, include_review: bool, include_temporal: bool):
        """Acknowledge a verified full PlayStyle export and the extras it contains."""
        _check_fingerprint(fingerprint)
        if fingerprint is None or not fingerprint.ready:
            raise ValueError("A verified export must contain a ready PlayStyle")
        if type(include_review) is not bool or type(include_temporal) is not bool:
            raise ValueError("Export coverage options must be booleans")
        if (include_review and fingerprint.review is None) or (include_temporal and fingerprint.temporal is None):
            raise ValueError("Export coverage does not match the fingerprint")
        saved = replace(fingerprint, review=fingerprint.review if include_review else None,
                        temporal=fingerprint.temporal if include_temporal else None)
        recent = tuple(item for item in self._saved if item != saved)
        self._saved = (saved, *recent[:_HISTORY_LIMIT - 1])

    def missing(self, fingerprint) -> tuple[str, ...]:
        """Report missing content in samples, review, temporal order."""
        _check_fingerprint(fingerprint)
        if fingerprint is None:
            return ()
        matches = tuple(item for item in self._saved
                        if (item.count, item.ready, item.core)
                        == (fingerprint.count, fingerprint.ready, fingerprint.core))
        if not matches:
            return ("samples",)
        missing = []
        for part in ("review", "temporal"):
            value = getattr(fingerprint, part)
            if value is not None and all(getattr(item, part) != value for item in matches):
                missing.append(part)
        return tuple(missing)
