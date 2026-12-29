"""Local numerical video models built from explicitly reviewed evidence.

OpenAI-Codex_SourceCode02
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, ConfirmedTruth, EvidenceBook, InputLink,
)

_LIMIT = 8 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_MAX_FEATURES = 256
_DISTANCE_LIMIT = 0.12
_MARGIN = 0.025


def _int(value: object, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid_number")
    return value


def _sha(value: object) -> str:
    if type(value) is not str or not _SHA.fullmatch(value):
        raise ValueError("invalid_sha256")
    return value


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _hash(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _fields(value: object, keys: set[str]) -> dict:
    if type(value) is not dict or set(value) != keys:
        raise ValueError("invalid_fields")
    return value


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _constant(_value):
    raise ValueError("invalid_number")


def _rect(value: object) -> tuple[int, int, int, int]:
    if type(value) not in (tuple, list) or len(value) != 4:
        raise ValueError("invalid_rect")
    x, y, w, h = (_int(v, 0, 65535) for v in value)
    if not w or not h or x + w > 65535 or y + h > 65535:
        raise ValueError("invalid_rect")
    return x, y, w, h


@dataclass(frozen=True, slots=True)
class Frame:
    at_ms: int
    luma: tuple[int, ...]
    change_milli: int
    dx: int | None
    dy: int | None

    def __post_init__(self):
        _int(self.at_ms, 0, (1 << 63) - 1)
        if type(self.luma) is not tuple or len(self.luma) != 64:
            raise ValueError("invalid_luma")
        for value in self.luma:
            _int(value, 0, 255)
        _int(self.change_milli, 0, 1000)
        for value in (self.dx, self.dy):
            if value is not None:
                _int(value, -65535, 65535)
        if (self.dx is None) != (self.dy is None):
            raise ValueError("incomplete_motion")

    @classmethod
    def from_dict(cls, value: dict) -> Frame:
        row = _fields(value, {"at_ms", "luma", "change_milli", "dx", "dy"})
        if type(row["luma"]) is not list or len(row["luma"]) != 64:
            raise ValueError("invalid_luma")
        return cls(row["at_ms"], tuple(row["luma"]), row["change_milli"], row["dx"], row["dy"])

    def to_dict(self) -> dict:
        return {"at_ms": self.at_ms, "luma": list(self.luma), "change_milli": self.change_milli,
                "dx": self.dx, "dy": self.dy}


@dataclass(frozen=True, slots=True)
class FeatureEvidence:
    """Caller-attested clip identity and mask geometry for one evidence frame.

    The capture service must establish that these masks were applied before
    feature extraction. A digest detects changes and does not authenticate a clip.
    """
    evidence_id: str
    clip_id: str
    clip_sha256: str
    scope_id: str
    masks: tuple[tuple[int, int, int, int], ...]
    frame: Frame

    def __post_init__(self):
        from shadowplayer_worker.workspace.video_evidence import _id
        for value in (self.evidence_id, self.clip_id, self.scope_id):
            _id(value)
        _sha(self.clip_sha256)
        if type(self.frame) is not Frame or type(self.masks) is not tuple or len(self.masks) > 64:
            raise ValueError("invalid_features")
        if any(type(rect) is not tuple or _rect(rect) != rect for rect in self.masks):
            raise ValueError("invalid_masks")
        if len(set(self.masks)) != len(self.masks):
            raise ValueError("duplicate_mask")

    def _data(self) -> dict:
        return {"evidence_id": self.evidence_id, "clip_id": self.clip_id,
                "clip_sha256": self.clip_sha256, "scope_id": self.scope_id,
                "masks": [list(r) for r in self.masks], "frame": self.frame.to_dict()}


def _geometry(scope: AuthorizedScope, masks: tuple) -> tuple:
    if type(scope) is not AuthorizedScope or type(masks) is not tuple or len(masks) > 64:
        raise ValueError("invalid_scope")
    x, y, w, h = scope.rect
    for rect in masks:
        if type(rect) is not tuple:
            raise ValueError("invalid_masks")
        a, b, c, d = _rect(rect)
        if not (x <= a and y <= b and a + c <= x + w and b + d <= y + h):
            raise ValueError("mask_outside_scope")
    if len(set(masks)) != len(masks):
        raise ValueError("duplicate_mask")
    return scope.rect, tuple(sorted(masks))


def _feature_digest(feature: FeatureEvidence, scope: AuthorizedScope) -> str:
    return _hash({"feature": feature._data(), "scope": {
        "id": scope.id, "clip_id": scope.clip_id, "authorization_id": scope.authorization_id,
        "start_ms": scope.start_ms, "end_ms": scope.end_ms, "rect": list(scope.rect),
    }})


def _distance(a: Frame, b: Frame) -> float:
    # Time identifies evidence and is deliberately excluded from inference.
    if (a.dx is None) != (b.dx is None):
        return float("inf")
    luma = sum(abs(x - y) for x, y in zip(a.luma, b.luma)) / (64 * 255)
    change = abs(a.change_milli - b.change_milli) / 1000
    if a.dx is None:
        return 0.8 * luma + 0.2 * change
    motion = (min(abs(a.dx - b.dx) / 32, 1) + min(abs(a.dy - b.dy) / 32, 1)) / 2
    return 0.7 * luma + 0.15 * change + 0.15 * motion


# OpenAI-Codex_CrossSourceAB: Match the extractor's floor(local * 8 / size) cells.
def _visible_cells(rect: tuple, masks: tuple) -> tuple[int, ...]:
    x, y, width, height = rect
    xs = tuple(x + (i * width + 7) // 8 for i in range(9))
    ys = tuple(y + (i * height + 7) // 8 for i in range(9))
    visible = []
    for row in range(8):
        for col in range(8):
            left, right = xs[col], xs[col + 1]
            top, bottom = ys[row], ys[row + 1]
            if left == right or top == bottom:
                continue
            if any(left < mx + mw and mx < right and top < my + mh and my < bottom
                   for mx, my, mw, mh in masks):
                continue
            visible.append(row * 8 + col)
    return tuple(visible)


def _visible_distance(a: Frame, b: Frame, cells: tuple[int, ...]) -> tuple[float, float]:
    # Preserve the original distance as a lower bound for the new score.
    original = _distance(a, b)
    if (a.dx is None) != (b.dx is None):
        return original, original
    luma = sum(abs(a.luma[i] - b.luma[i]) for i in cells) / (len(cells) * 255)
    change = abs(a.change_milli - b.change_milli) / 1000
    if a.dx is None:
        visible = 0.8 * luma + 0.2 * change
    else:
        motion = (min(abs(a.dx - b.dx) / 32, 1) + min(abs(a.dy - b.dy) / 32, 1)) / 2
        visible = 0.7 * luma + 0.15 * change + 0.15 * motion
    return original, max(original, visible)


def _label(link: InputLink) -> tuple[str | None, str | None, str | None]:
    return link.binding_id, link.object_id, link.card_id


@dataclass(frozen=True, slots=True)
class SourcePrediction:
    """Independent-source suggestion. Offset is an estimate, not a measured input."""

    status: str
    label: tuple[str | None, str | None, str | None] | None
    sources: int
    offset_ms: int | None


@dataclass(frozen=True, slots=True)
class Prediction:
    """A suggestion only. An absent label is an explicit abstention."""
    status: str
    label: tuple[str | None, str | None, str | None] | None
    support: int


def _merge_books(left: EvidenceBook, right: EvidenceBook) -> EvidenceBook:
    # Reconcile only identical records and prefix-compatible review histories.
    # OpenAI-Codex_ReviewOrderAN: Preserve the complete review sequence when
    # importing an identical or wholly empty book. Revalidate and copy it.
    left_json, right_json = left.to_json(), right.to_json()
    a, b = json.loads(left_json), json.loads(right_json)
    groups = ("scopes", "evidence", "proposals", "reviews")
    if left_json == right_json or all(not a[group] for group in groups):
        return EvidenceBook.from_json(right_json)
    if all(not b[group] for group in groups):
        return EvidenceBook.from_json(left_json)
    result = {"version": 1}
    for group in ("scopes", "evidence", "proposals"):
        merged = {}
        for row in a[group] + b[group]:
            if row["id"] in merged and merged[row["id"]] != row:
                raise ValueError("identity_conflict")
            merged[row["id"]] = row
        result[group] = [merged[k] for k in sorted(merged)]
    histories = {}
    for document in (a, b):
        current = {}
        for row in document["reviews"]:
            current.setdefault(row["proposal_id"], []).append(
                {k: v for k, v in row.items() if k != "sequence"})
        for key, history in current.items():
            old = histories.get(key, [])
            shared = min(len(old), len(history))
            if old[:shared] != history[:shared]:
                raise ValueError("review_conflict")
            if len(history) > len(old):
                histories[key] = history
    reviews = []
    for key in sorted(histories):
        for row in histories[key]:
            reviews.append({**row, "sequence": len(reviews) + 1})
    result["reviews"] = reviews
    return EvidenceBook.from_json(_canonical(result).decode("ascii"))


class VideoModel:
    """Portable local model with an immutable evidence snapshot and no media.

    Callers must verify authorization and imported reviewer identities. No method
    captures video, opens files, or executes a predicted action.
    """

    def __init__(self, book: EvidenceBook, features: tuple[FeatureEvidence, ...]):
        if type(book) is not EvidenceBook or type(features) is not tuple or len(features) > _MAX_FEATURES:
            raise ValueError("invalid_model")
        self._book = EvidenceBook.from_json(book.to_json())
        self._features = {}
        clips = {}
        frames = {}
        for feature in features:
            if type(feature) is not FeatureEvidence:
                raise ValueError("invalid_features")
            evidence = self._book.get_evidence(feature.evidence_id)
            scope = self._book.get_scope(feature.scope_id)
            if (evidence is None or scope is None or evidence.scope_id != scope.id
                    or scope.clip_id != feature.clip_id
                    or not evidence.start_ms <= feature.frame.at_ms < evidence.end_ms):
                raise ValueError("evidence_mismatch")
            _geometry(scope, feature.masks)
            if feature.clip_id in clips and clips[feature.clip_id] != feature.clip_sha256:
                raise ValueError("clip_conflict")
            clips[feature.clip_id] = feature.clip_sha256
            key = (feature.clip_sha256, feature.frame.at_ms, _geometry(scope, feature.masks))
            if key in frames and frames[key] != feature.frame:
                raise ValueError("frame_conflict")
            frames[key] = feature.frame
            if feature.evidence_id in self._features:
                if self._features[feature.evidence_id] != feature:
                    raise ValueError("feature_conflict")
            self._features[feature.evidence_id] = feature

    def _active(self) -> tuple[tuple[ConfirmedTruth, FeatureEvidence], ...]:
        return tuple((truth, self._features[truth.evidence_id])
                     for truth in self._book.confirmed_truths() if truth.evidence_id in self._features)

    def predict(self, frame: Frame, scope: AuthorizedScope,
                masks: tuple[tuple[int, int, int, int], ...]) -> Prediction:
        if type(frame) is not Frame:
            raise ValueError("invalid_frame")
        geometry = _geometry(scope, masks)
        if not scope.start_ms <= frame.at_ms < scope.end_ms:
            raise ValueError("outside_scope")
        # Media identity survives clip aliases, segment splits and imports.
        # Labels from other regions can contradict this frame, but never add votes.
        groups = {}
        for truth, feature in self._active():
            key = (feature.clip_sha256, feature.frame.at_ms)
            entry = groups.setdefault(key, [None, set()])
            entry[1].add(_label(truth.link))
            origin = self._book.get_scope(feature.scope_id)
            if _geometry(origin, feature.masks) == geometry:
                entry[0] = feature.frame
        groups = {key: value for key, value in groups.items() if value[0] is not None}
        if not groups:
            return Prediction("insufficient", None, 0)
        neighbors = sorted((_distance(frame, value[0]), key, value[1])
                           for key, value in groups.items())
        best = neighbors[0][0]
        if best > _DISTANCE_LIMIT:
            return Prediction("unfamiliar", None, 0)
        close = [labels for distance, _, labels in neighbors if distance <= best + _MARGIN
                 and distance <= _DISTANCE_LIMIT]
        labels = set().union(*close)
        if len(labels) != 1:
            return Prediction("conflict", None, len(close))
        label = next(iter(labels))
        support = sum(1 for distance, _, values in neighbors
                      if distance <= _DISTANCE_LIMIT and values == {label})
        if support < 2:
            return Prediction("insufficient", None, support)
        return Prediction("predicted", label, support)

    # OpenAI-Codex_CrossSourceAB: Never use the target's own media as evidence.
    def predict_other_sources(self, evidence_id: str) -> SourcePrediction:
        """Suggest from reviewed, geometrically matching, independent media only."""
        if type(evidence_id) is not str or evidence_id not in self._features:
            raise ValueError("unknown_evidence")
        target = self._features[evidence_id]
        evidence = self._book.get_evidence(target.evidence_id)
        scope = self._book.get_scope(target.scope_id)
        if (evidence is None or scope is None or evidence.scope_id != scope.id
                or scope.clip_id != target.clip_id
                or not evidence.start_ms <= target.frame.at_ms < evidence.end_ms):
            raise ValueError("evidence_mismatch")
        geometry = _geometry(scope, target.masks)
        cells = _visible_cells(*geometry)
        if not cells:
            return SourcePrediction("insufficient", None, 0, None)

        # Collapse duplicate reviews of the same media frame. Geometry is checked
        # before considering a label; aliases and the target SHA cannot vote.
        groups = {}
        for truth, feature in self._active():
            if feature.clip_sha256 == target.clip_sha256:
                continue
            origin = self._book.get_scope(feature.scope_id)
            if _geometry(origin, feature.masks) != geometry:
                continue
            key = (feature.clip_sha256, feature.frame.at_ms)
            frame, labels, times = groups.setdefault(key, (feature.frame, set(), set()))
            labels.add(_label(truth.link))
            times.add(truth.link.input_ms)

        if not groups:
            return SourcePrediction("insufficient", None, 0, None)
        distances = [(*_visible_distance(target.frame, frame, cells), sha, at, labels, times)
                     for (sha, at), (frame, labels, times) in groups.items()]
        original_best = min(row[0] for row in distances)
        eligible = [row for row in distances if row[0] <= _DISTANCE_LIMIT
                    and row[0] <= original_best + _MARGIN]
        best = min((row[1] for row in eligible), default=float("inf"))
        if best > _DISTANCE_LIMIT:
            return SourcePrediction("unfamiliar", None, 0, None)
        near = [(distance, sha, at, labels, times)
                for _, distance, sha, at, labels, times in eligible
                if distance <= _DISTANCE_LIMIT and distance <= best + _MARGIN]
        sources = len({row[1] for row in near})
        labels = set().union(*(row[3] for row in near))
        if len(labels) != 1:
            return SourcePrediction("conflict", None, sources, None)
        if sources < 2:
            return SourcePrediction("insufficient", None, sources, None)
        label = next(iter(labels))
        offset = None
        if label[0] is not None:
            # Each source contributes only its uniquely closest frame. Ties or
            # conflicting timestamps at that frame make timing ambiguous.
            by_source = {}
            for distance, sha, at, _, times in near:
                by_source.setdefault(sha, []).append((distance, at, times))
            offsets = []
            for entries in by_source.values():
                nearest = min(row[0] for row in entries)
                closest = [row for row in entries if row[0] == nearest]
                if len(closest) != 1 or len(closest[0][2]) != 1:
                    return SourcePrediction("predicted", label, sources, None)
                _, at, times = closest[0]
                input_ms = next(iter(times))
                delta = input_ms - at
                # Zero can be a default timestamp or a same-frame placeholder.
                if input_ms != 0 and delta != 0:
                    offsets.append(delta)
            if (len(offsets) >= 2 and (all(x > 0 for x in offsets) or all(x < 0 for x in offsets))
                    and max(offsets) - min(offsets) <= 50 and all(abs(x) <= 1000 for x in offsets)):
                estimate = sorted(offsets)[(len(offsets) - 1) // 2]
                if evidence.start_ms <= target.frame.at_ms + estimate < evidence.end_ms:
                    offset = estimate
        return SourcePrediction("predicted", label, sources, offset)

    def merge(self, other: VideoModel) -> VideoModel:
        if type(other) is not VideoModel:
            raise ValueError("invalid_model")
        book = _merge_books(self._book, other._book)
        features = dict(self._features)
        for key, feature in other._features.items():
            if key in features and features[key] != feature:
                raise ValueError("feature_conflict")
            features[key] = feature
        return VideoModel(book, tuple(features[k] for k in sorted(features)))

    def to_bytes(self) -> bytes:
        rows = []
        for key in sorted(self._features):
            feature = self._features[key]
            scope = self._book.get_scope(feature.scope_id)
            rows.append({**feature._data(), "sha256": _feature_digest(feature, scope)})
        body = {"version": 1, "book": json.loads(self._book.to_json()), "features": rows}
        encoded = _canonical({"body": body, "sha256": _hash(body)})
        if len(encoded) > _LIMIT:
            raise ValueError("document_limit")
        return encoded

    @classmethod
    def from_bytes(cls, data: bytes, *, trusted_reviews: bool = False) -> VideoModel:
        if trusted_reviews is not True:
            raise ValueError("untrusted_reviews")
        if type(data) is not bytes or len(data) > _LIMIT:
            raise ValueError("document_limit")
        try:
            outer = _fields(json.loads(data.decode("utf-8", "strict"), object_pairs_hook=_pairs,
                                       parse_constant=_constant), {"body", "sha256"})
            body = _fields(outer["body"], {"version", "book", "features"})
            if _sha(outer["sha256"]) != _hash(body):
                raise ValueError("digest_mismatch")
            if type(body["version"]) is not int or body["version"] != 1:
                raise ValueError("unsupported_version")
            book = EvidenceBook.from_json(_canonical(body["book"]).decode("ascii"))
            rows = body["features"]
            if type(rows) is not list or len(rows) > _MAX_FEATURES:
                raise ValueError("invalid_features")
            features = []
            for raw in rows:
                row = _fields(raw, {"evidence_id", "clip_id", "clip_sha256", "scope_id",
                                    "masks", "frame", "sha256"})
                if type(row["masks"]) is not list or len(row["masks"]) > 64:
                    raise ValueError("invalid_masks")
                feature = FeatureEvidence(row["evidence_id"], row["clip_id"], row["clip_sha256"],
                                          row["scope_id"], tuple(_rect(r) for r in row["masks"]),
                                          Frame.from_dict(row["frame"]))
                scope = book.get_scope(feature.scope_id)
                if scope is None or _feature_digest(feature, scope) != _sha(row["sha256"]):
                    raise ValueError("feature_digest_mismatch")
                features.append(feature)
            return cls(book, tuple(features))
        except (UnicodeError, json.JSONDecodeError, RecursionError, TypeError, KeyError):
            raise ValueError("invalid_document") from None
