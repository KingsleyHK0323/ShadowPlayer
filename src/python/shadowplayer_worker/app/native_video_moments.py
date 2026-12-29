"""Bounded, local-only helpers for reviewing retained video moments.

OpenAI-Codex_MomentsCoreX
"""
from __future__ import annotations

import re
from collections.abc import Callable

from shadowplayer_worker.learning.video_learning import FeatureEvidence
from shadowplayer_worker.workspace.video_evidence import AuthorizedScope, EvidenceBook

_MAX_TIME = (1 << 63) - 1
_TIME = re.compile(r"(?:(\d{1,6}):([0-5]\d):([0-5]\d)(?:\.(\d{1,3}))?|(\d{1,12}))\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{64}\Z")


def _integer(value, low=0, high=_MAX_TIME):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid_time")
    return value


def annotation_window(frame_ms: int, start_ms: int, end_ms: int) -> tuple[int, int]:
    """Return the half-open annotation window within an existing evidence interval."""
    _integer(frame_ms)
    _integer(start_ms)
    _integer(end_ms)
    if not start_ms <= frame_ms < end_ms:
        raise ValueError("outside_evidence")
    return max(start_ms, frame_ms - 1000), min(end_ms, frame_ms + 1001)


def _parse_time(value: str) -> int:
    if type(value) is not str or len(value) > 32:
        raise ValueError("invalid_time")
    match = _TIME.fullmatch(value)
    if match is None:
        raise ValueError("invalid_time")
    hours, minutes, seconds, fraction, milliseconds = match.groups()
    if milliseconds is not None:
        return _integer(int(milliseconds))
    return _integer(((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000
                    + int((fraction or "").ljust(3, "0")))


def align_input(frame_ms: int, start_ms: int, end_ms: int, value: str, *,
                correction: bool = False, previous_input_ms: int | None = None) -> int:
    """Resolve an explicitly entered input time within the selected evidence only.

    An empty new value uses the frame time. An empty correction preserves the
    latest verified input time; the caller must obtain it from the selected review.
    """
    if type(correction) is not bool or type(value) is not str:
        raise ValueError("invalid_time")
    start, end = annotation_window(frame_ms, start_ms, end_ms)
    if correction:
        _integer(previous_input_ms)
        if not start <= previous_input_ms < end:
            raise ValueError("outside_evidence")
    elif previous_input_ms is not None:
        raise ValueError("unexpected_previous_time")
    result = (previous_input_ms if correction else frame_ms) if value == "" else _parse_time(value)
    if not start <= result < end:
        raise ValueError("outside_evidence")
    return result


def available_moments(*, book: EvidenceBook, clip: dict, scope: AuthorizedScope | None,
                      features: tuple[FeatureEvidence, ...], authorization_id: str | None,
                      locally_verified: Callable[[FeatureEvidence], bool]) -> list[dict]:
    """Project only locally verified frames of the currently authorized clip.

    The host must establish a live grant and supply its authorization ID and its
    session-local verifier. This function never opens media or grants permission.
    Existing evidence intervals remain authoritative, including legacy 1 ms spans.
    """
    if scope is None or authorization_id is None:
        return []
    if type(book) is not EvidenceBook or type(scope) is not AuthorizedScope or type(clip) is not dict:
        raise ValueError("invalid_scope")
    if type(features) is not tuple or len(features) > 256 or not callable(locally_verified):
        raise ValueError("invalid_features")
    _integer(clip.get("start"))
    _integer(clip.get("end"))
    area = clip.get("area")
    if (type(area) is not dict or set(area) != {"scope_id", "authorization_id", "rect"}
            or scope != book.get_scope(scope.id) or scope.clip_id != clip.get("id")
            or scope.authorization_id != authorization_id or area["scope_id"] != scope.id
            or area["authorization_id"] != authorization_id or type(area["rect"]) not in (list, tuple)
            or len(area["rect"]) != 4 or any(type(v) is not int for v in area["rect"])
            or tuple(area["rect"]) != scope.rect or clip.get("start") != scope.start_ms
            or clip.get("end") != scope.end_ms):
        return []
    digest = clip.get("sha256")
    if type(digest) is not str or _SHA.fullmatch(digest) is None:
        raise ValueError("invalid_source")
    masks = clip.get("masks")
    if type(masks) not in (list, tuple) or len(masks) > 64:
        raise ValueError("invalid_masks")
    normalized = []
    x, y, width, height = scope.rect
    for rect in masks:
        if type(rect) not in (list, tuple) or len(rect) != 4 or any(type(v) is not int for v in rect):
            raise ValueError("invalid_masks")
        left, top, w, h = rect
        if w <= 0 or h <= 0 or left < x or top < y or left + w > x + width or top + h > y + height:
            raise ValueError("invalid_masks")
        normalized.append(tuple(rect))
    masks = tuple(normalized)
    if len(set(masks)) != len(masks):
        raise ValueError("invalid_masks")
    rows = []
    seen = set()
    for feature in features:
        if type(feature) is not FeatureEvidence:
            raise ValueError("invalid_features")
        if (feature.clip_id != scope.clip_id or feature.clip_sha256 != digest
                or feature.scope_id != scope.id or feature.masks != masks):
            continue
        evidence = book.get_evidence(feature.evidence_id)
        frame = feature.frame
        if (evidence is None or evidence.scope_id != scope.id
                or not scope.start_ms <= evidence.start_ms <= frame.at_ms < evidence.end_ms <= scope.end_ms):
            continue
        if locally_verified(feature) is not True:
            continue
        start, end = annotation_window(frame.at_ms, evidence.start_ms, evidence.end_ms)
        if frame.at_ms in seen:
            raise ValueError("ambiguous_frame")
        seen.add(frame.at_ms)
        rows.append({"frame_ms": frame.at_ms, "start_ms": start, "end_ms": end,
                     "change_milli": frame.change_milli, "dx": frame.dx, "dy": frame.dy})
    return sorted(rows, key=lambda row: row["frame_ms"])
