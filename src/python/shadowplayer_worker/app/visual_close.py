"""Check whether in-memory visual projects have a verified ZIP. OpenAI-Codex_SourceCode04."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256
from weakref import ReferenceType, WeakKeyDictionary, ref

from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample,
    visual_examples_to_dict,
)
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject


_VALIDATION_ERRORS = (AttributeError, MemoryError, OverflowError, RuntimeError, TypeError, ValueError)


@dataclass(frozen=True, slots=True)
class VisualSaveSnapshot:
    """Counts and a comparison witness that hold no project or row data."""

    unsaved_projects: int | None
    unsaved_examples: int | None
    _projects: tuple[tuple[ReferenceType[VisualTeachingProject], str], ...] = field(repr=False)
    # An unverifiable read cannot validate another read after a confirmation.
    _unknown: object | None = field(default=None, repr=False)


def _check_projects(projects: tuple[VisualTeachingProject, ...]) -> None:
    if (
        type(projects) is not tuple
        or any(type(project) is not VisualTeachingProject for project in projects)
        or len(set(projects)) != len(projects)
    ):
        raise ValueError("Expected distinct visual teaching projects")


def _canonical_rows(rows: tuple[VisualExample, ...]) -> bytes:
    if type(rows) is not tuple or any(type(row) is not VisualExample for row in rows):
        raise ValueError("Expected confirmed visual example rows")
    document = visual_examples_to_dict(rows)
    return json.dumps(
        document, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"),
    ).encode("ascii")


class VisualSaveHistory:
    """Track the last verified contents of each live project on the UI thread."""

    __slots__ = ("_saved",)

    def __init__(self) -> None:
        self._saved: WeakKeyDictionary[VisualTeachingProject, str] = WeakKeyDictionary()

    def snapshot(self, projects: tuple[VisualTeachingProject, ...]) -> VisualSaveSnapshot:
        """Capture close-review state, with unknown counts on validation failure."""
        try:
            _check_projects(projects)
            unsaved_projects = 0
            unsaved_examples = 0
            project_states = []
            for project in projects:
                rows = tuple(project.examples)
                digest = sha256(_canonical_rows(rows)).hexdigest()
                project_states.append((ref(project), digest))
                if rows and self._saved.get(project) != digest:
                    unsaved_projects += 1
                    unsaved_examples += len(rows)
            return VisualSaveSnapshot(unsaved_projects, unsaved_examples, tuple(project_states))
        except _VALIDATION_ERRORS:
            return VisualSaveSnapshot(None, None, (), object())

    def remember(
        self,
        projects: tuple[VisualTeachingProject, ...],
        included_groups: tuple[tuple[VisualExample, ...], ...],
    ) -> bool:
        """Acknowledge groups from a committed import or verified export as one update."""
        try:
            _check_projects(projects)
            if not projects or type(included_groups) is not tuple or len(projects) != len(included_groups):
                return False
            updated = self._saved.copy()
            for project, included in zip(projects, included_groups, strict=True):
                rows = tuple(project.examples)
                if not rows:
                    return False
                current = _canonical_rows(rows)
                if current != _canonical_rows(included):
                    return False
                updated[project] = sha256(current).hexdigest()
        except _VALIDATION_ERRORS:
            return False
        self._saved = updated
        return True
