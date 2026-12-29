"""Local, reviewable references to authorized video evidence. No media is stored.

OpenAI-Codex_Evidence57
OpenAI-Codex_ManualLinkAE
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re

VERSION = 1
MAX_ITEMS = 256
MAX_REVIEWS = 1024
MAX_OBSERVATIONS = 16
MAX_JSON_BYTES = 8 * 1024 * 1024
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", re.ASCII)
_KNOWLEDGE_LINK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", re.ASCII)


def _id(value: object) -> str:
    if type(value) is not str or _ID.fullmatch(value) is None:
        raise ValueError("invalid_id")
    return value


def valid_link_id(kind: object, value: object) -> bool:
    """Validate link IDs without changing the identifiers used by other records."""
    if type(kind) is not str or kind not in ("binding_id", "object_id", "card_id") or type(value) is not str:
        return False
    return (_ID.fullmatch(value) is not None or
            kind in ("object_id", "card_id") and _KNOWLEDGE_LINK_ID.fullmatch(value) is not None)


def _number(value: object, maximum: int = (1 << 63) - 1) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("invalid_number")
    return value


def _interval(start: int, end: int) -> None:
    if _number(start) >= _number(end):
        raise ValueError("invalid_interval")


def _fields(value: object, names: tuple[str, ...]) -> dict:
    if type(value) is not dict or set(value) != set(names):
        raise ValueError("invalid_fields")
    return value


@dataclass(frozen=True, slots=True)
class AuthorizedScope:
    """Caller-supplied authorization reference and a half-open video interval."""

    id: str
    clip_id: str
    authorization_id: str
    start_ms: int
    end_ms: int
    rect: tuple[int, int, int, int]

    def __post_init__(self):
        for value in (self.id, self.clip_id, self.authorization_id):
            _id(value)
        _interval(self.start_ms, self.end_ms)
        if type(self.rect) is not tuple or len(self.rect) != 4:
            raise ValueError("invalid_rect")
        x, y, w, h = (_number(v, 65535) for v in self.rect)
        if not w or not h or x + w > 65535 or y + h > 65535:
            raise ValueError("invalid_rect")


@dataclass(frozen=True, slots=True)
class InputLink:
    """Stable binding or object IDs and a timestamp on the clip timeline."""

    binding_id: str | None
    object_id: str | None
    input_ms: int
    card_id: str | None = None

    def __post_init__(self):
        if self.binding_id is None and self.object_id is None and self.card_id is None:
            raise ValueError("missing_link")
        for kind, value in (("binding_id", self.binding_id), ("object_id", self.object_id), ("card_id", self.card_id)):
            if value is not None and not valid_link_id(kind, value):
                raise ValueError("invalid_id")
        _number(self.input_ms)


@dataclass(frozen=True, slots=True)
class Evidence:
    """Observed input links are separate from any proposed interpretation."""

    id: str
    scope_id: str
    start_ms: int
    end_ms: int
    observations: tuple[InputLink, ...] = ()

    def __post_init__(self):
        _id(self.id)
        _id(self.scope_id)
        _interval(self.start_ms, self.end_ms)
        if type(self.observations) is not tuple or len(self.observations) > MAX_OBSERVATIONS:
            raise ValueError("invalid_observations")
        for link in self.observations:
            _link_in_interval(link, self.start_ms, self.end_ms)


def _link_in_interval(link: InputLink, start: int, end: int) -> None:
    if type(link) is not InputLink or not start <= link.input_ms < end:
        raise ValueError("invalid_link_time")


@dataclass(frozen=True, slots=True)
class Proposal:
    id: str
    evidence_id: str
    model_id: str
    link: InputLink

    def __post_init__(self):
        for value in (self.id, self.evidence_id, self.model_id):
            _id(value)
        if type(self.link) is not InputLink:
            raise ValueError("invalid_link")


@dataclass(frozen=True, slots=True)
class Review:
    sequence: int
    proposal_id: str
    reviewer_id: str
    reviewed_at_ms: int
    decision: str
    replacement: InputLink | None

    def __post_init__(self):
        if not 1 <= _number(self.sequence, MAX_REVIEWS):
            raise ValueError("invalid_sequence")
        _id(self.proposal_id)
        _id(self.reviewer_id)
        _number(self.reviewed_at_ms)
        if type(self.decision) is not str or self.decision not in ("confirm", "correct", "reject"):
            raise ValueError("invalid_decision")
        if self.decision == "correct":
            if type(self.replacement) is not InputLink:
                raise ValueError("missing_replacement")
        elif self.replacement is not None:
            raise ValueError("unexpected_replacement")


@dataclass(frozen=True, slots=True)
class ConfirmedTruth:
    proposal_id: str
    evidence_id: str
    review_sequence: int
    link: InputLink


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _no_constant(_value):
    raise ValueError("invalid_number")


def _array(value: object, limit: int) -> list:
    if type(value) is not list or len(value) > limit:
        raise ValueError("invalid_array")
    return value


def _parse_link(value) -> InputLink:
    return InputLink(**_fields(value, ("binding_id", "object_id", "input_ms", "card_id")))


class EvidenceBook:
    """In-memory evidence and append-only reviews. Callers verify authorization IDs.

    No paths, frames, credentials or model execution are accepted. An explicit
    rejection supersedes an earlier confirmation. Cancellation changes nothing.
    Imported review identities and authorization references are assertions;
    the caller must establish their trust before using imported truth.
    """

    def __init__(self):
        self._scopes: dict[str, AuthorizedScope] = {}
        self._evidence: dict[str, Evidence] = {}
        self._proposals: dict[str, Proposal] = {}
        self._reviews: list[Review] = []

    @staticmethod
    def _insert(table, item, expected):
        if type(item) is not expected or item.id in table or len(table) >= MAX_ITEMS:
            raise ValueError("invalid_or_duplicate_item")
        table[item.id] = item

    def add_scope(self, scope: AuthorizedScope) -> None:
        self._insert(self._scopes, scope, AuthorizedScope)

    def add_evidence(self, evidence: Evidence) -> None:
        if type(evidence) is not Evidence:
            raise ValueError("invalid_evidence")
        scope = self._scopes.get(evidence.scope_id)
        if scope is None or not scope.start_ms <= evidence.start_ms < evidence.end_ms <= scope.end_ms:
            raise ValueError("outside_scope")
        self._insert(self._evidence, evidence, Evidence)

    def add_proposal(self, proposal: Proposal) -> None:
        if type(proposal) is not Proposal:
            raise ValueError("invalid_proposal")
        evidence = self._evidence.get(proposal.evidence_id)
        if evidence is None:
            raise ValueError("unknown_evidence")
        _link_in_interval(proposal.link, evidence.start_ms, evidence.end_ms)
        self._insert(self._proposals, proposal, Proposal)

    def review(self, proposal_id: str, reviewer_id: str, decision: str,
               reviewed_at_ms: int, replacement: InputLink | None = None) -> Review | None:
        _id(proposal_id)
        _id(reviewer_id)
        _number(reviewed_at_ms)
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise ValueError("unknown_proposal")
        if type(decision) is not str:
            raise ValueError("invalid_decision")
        if decision == "cancel":
            if replacement is not None:
                raise ValueError("unexpected_replacement")
            return None
        review = Review(len(self._reviews) + 1, proposal_id, reviewer_id,
                        reviewed_at_ms, decision, replacement)
        if replacement is not None:
            evidence = self._evidence[proposal.evidence_id]
            _link_in_interval(replacement, evidence.start_ms, evidence.end_ms)
        self._reviews.append(review)
        return review

    def get_scope(self, scope_id: str) -> AuthorizedScope | None:
        return self._scopes.get(_id(scope_id))

    def get_evidence(self, evidence_id: str) -> Evidence | None:
        return self._evidence.get(_id(evidence_id))

    def get_proposal(self, proposal_id: str) -> Proposal | None:
        return self._proposals.get(_id(proposal_id))

    def review_history(self, proposal_id: str) -> tuple[Review, ...]:
        if _id(proposal_id) not in self._proposals:
            raise ValueError("unknown_proposal")
        return tuple(r for r in self._reviews if r.proposal_id == proposal_id)

    def review_status(self, proposal_id: str) -> str:
        history = self.review_history(proposal_id)
        return history[-1].decision if history else "pending"

    def confirmed_truths(self) -> tuple[ConfirmedTruth, ...]:
        latest = {review.proposal_id: review for review in self._reviews}
        result = []
        for proposal_id, proposal in self._proposals.items():
            review = latest.get(proposal_id)
            if review is None or review.decision == "reject":
                continue
            link = review.replacement if review.decision == "correct" else proposal.link
            result.append(ConfirmedTruth(proposal_id, proposal.evidence_id, review.sequence, link))
        return tuple(result)

    def to_json(self) -> str:
        document = {"version": VERSION,
                    "scopes": [asdict(v) for v in self._scopes.values()],
                    "evidence": [asdict(v) for v in self._evidence.values()],
                    "proposals": [asdict(v) for v in self._proposals.values()],
                    "reviews": [asdict(v) for v in self._reviews]}
        text = json.dumps(document, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)
        if len(text.encode("utf-8")) > MAX_JSON_BYTES:
            raise ValueError("document_limit")
        return text

    @classmethod
    def from_json(cls, text: str) -> EvidenceBook:
        if type(text) is not str or len(text) > MAX_JSON_BYTES:
            raise ValueError("document_limit")
        try:
            if len(text.encode("utf-8")) > MAX_JSON_BYTES:
                raise ValueError("document_limit")
            data = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_no_constant)
            _fields(data, ("version", "scopes", "evidence", "proposals", "reviews"))
            if type(data["version"]) is not int or data["version"] != VERSION:
                raise ValueError("unsupported_version")
            book = cls()
            for value in _array(data["scopes"], MAX_ITEMS):
                row = _fields(value, ("id", "clip_id", "authorization_id", "start_ms", "end_ms", "rect"))
                rect = tuple(_array(row["rect"], 4))
                book.add_scope(AuthorizedScope(**{**row, "rect": rect}))
            for value in _array(data["evidence"], MAX_ITEMS):
                row = _fields(value, ("id", "scope_id", "start_ms", "end_ms", "observations"))
                observations = tuple(_parse_link(v) for v in _array(row["observations"], MAX_OBSERVATIONS))
                book.add_evidence(Evidence(**{**row, "observations": observations}))
            for value in _array(data["proposals"], MAX_ITEMS):
                row = _fields(value, ("id", "evidence_id", "model_id", "link"))
                book.add_proposal(Proposal(**{**row, "link": _parse_link(row["link"])}))
            for value in _array(data["reviews"], MAX_REVIEWS):
                row = _fields(value, ("sequence", "proposal_id", "reviewer_id", "reviewed_at_ms",
                                      "decision", "replacement"))
                if type(row["sequence"]) is not int or row["sequence"] != len(book._reviews) + 1:
                    raise ValueError("invalid_sequence")
                replacement = None if row["replacement"] is None else _parse_link(row["replacement"])
                if row["decision"] == "cancel":
                    raise ValueError("invalid_decision")
                book.review(row["proposal_id"], row["reviewer_id"], row["decision"],
                            row["reviewed_at_ms"], replacement)
            return book
        except (TypeError, KeyError, RecursionError, UnicodeError, json.JSONDecodeError):
            raise ValueError("invalid_document") from None
