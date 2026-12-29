"""Verify the hosted journey's fixed synthetic editor fixture.

OpenAI-Codex_editor_fixture_v
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import platform
import re
import stat
import sys


TARGET = "00-target.jsonl"
UNTOUCHED = "01-untouched.jsonl"
BACKUPS = ".shadowplayer-backups"
OTHER_BYTES = '{"v":"保留"}\n'.encode("utf-8")
BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class EditorEvidence:
    """Observed identities and hashes only. No document text or paths."""

    home_identity: tuple
    editor_identity: tuple
    target: tuple
    untouched: tuple


def _target_bytes(edited):
    lines = []
    for i in range(121):
        value = f"已改{i:03}" if edited and i in (0, 80) else f"繁中{i:03}"
        ending = ("\r\n", "\n", "\r")[i % 3]
        lines.append(f'{{"i":{i},"v":"{value}"}}' + ending)
    return BOM + "".join(lines).encode("utf-8")


def _approved_home(home, journey):
    """Require the journey's hosted, isolated home before accessing children."""
    qa = journey.qa
    qa.approved_environment(os.environ, sys.platform, platform.machine())
    temp = qa.regular_path(Path(os.environ.get("RUNNER_TEMP", "")), directory=True)
    qa.require(isinstance(home, Path) and home.is_absolute() and home.name == "home"
               and home.parent.parent == temp
               and re.fullmatch(r"shadowplayer-journey-[a-z0-9_]{8}", home.parent.name),
               "editor_environment")
    return qa.regular_path(home, directory=True)


def _identity(info):
    return info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), getattr(info, "st_file_attributes", 0) & 0x400


def _stamp(info):
    return _identity(info) + (info.st_size, info.st_mtime_ns, info.st_nlink)


def _directory(path, journey):
    journey.qa.regular_path(path, directory=True)
    info = path.lstat()
    journey.qa.require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                       "editor_path")
    return _identity(info)


def _file(path, expected, deadline, journey):
    """Compare bounded bytes through the same ordinary, single-link file."""
    qa = journey.qa
    journey.within_budget(deadline)
    qa.regular_path(path)
    before = path.lstat()
    qa.require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
               and not getattr(before, "st_file_attributes", 0) & 0x400
               and before.st_size == len(expected), "editor_bytes")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        qa.require(_stamp(opened) == _stamp(before), "editor_changed")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(len(expected) + 1)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    qa.regular_path(path)
    qa.require(_stamp(before) == _stamp(after) == _stamp(path.lstat()), "editor_changed")
    qa.require(data == expected, "editor_bytes")
    return _stamp(before), hashlib.sha256(data).hexdigest()


def _names(directory, limit, deadline, journey):
    before = _directory(directory, journey)
    names = []
    with os.scandir(directory) as entries:
        for entry in entries:
            journey.within_budget(deadline)
            journey.qa.require(len(names) < limit, "editor_tree")
            names.append(entry.name)
    journey.qa.require(_directory(directory, journey) == before, "editor_path")
    return set(names)


def _tree(root, edited, deadline, journey):
    qa = journey.qa
    allowed = {TARGET, UNTOUCHED} | ({BACKUPS} if edited else set())
    qa.require(_names(root, len(allowed), deadline, journey) == allowed, "editor_tree")
    target = _file(root / TARGET, _target_bytes(edited), deadline, journey)
    untouched = _file(root / UNTOUCHED, OTHER_BYTES, deadline, journey)
    if edited:
        directory = root / BACKUPS
        names = _names(directory, 1, deadline, journey)
        qa.require(len(names) == 1, "editor_backup")
        name = next(iter(names))
        qa.require(re.fullmatch(r"[0-9]+-[0-9a-f]{32}-00-target\.jsonl\.bak", name) is not None,
                   "editor_backup")
        _file(directory / name, _target_bytes(False), deadline, journey)
    return target, untouched


def prepare_editor(home, deadline, journey) -> EditorEvidence:
    """Create only the fixed, previously absent editor directory and two files."""
    try:
        journey.within_budget(deadline)
        home = _approved_home(home, journey)
        home_id = _directory(home, journey)
        root = home / "editor"
        journey.qa.require(not os.path.lexists(root), "editor_exists")
        root.mkdir(mode=0o700)
        root_id = _directory(root, journey)
        for name, data in ((TARGET, _target_bytes(False)), (UNTOUCHED, OTHER_BYTES)):
            journey.within_budget(deadline)
            with (root / name).open("xb") as stream:
                stream.write(data)
        target, untouched = _tree(root, False, deadline, journey)
        journey.qa.require(_directory(home, journey) == home_id
                           and _directory(root, journey) == root_id, "editor_path")
        return EditorEvidence(home_id, root_id, target, untouched)
    except (OSError, TypeError, ValueError, RuntimeError):
        raise journey.qa.Failure("editor_fixture") from None


def verify_editor(home, evidence, deadline, journey) -> None:
    """Verify exact saved bytes, original backup and unchanged sibling identity."""
    try:
        journey.within_budget(deadline)
        home = _approved_home(home, journey)
        root = home / "editor"
        journey.qa.require(type(evidence) is EditorEvidence
                           and _directory(home, journey) == evidence.home_identity
                           and _directory(root, journey) == evidence.editor_identity, "editor_path")
        target, untouched = _tree(root, True, deadline, journey)
        journey.qa.require(untouched == evidence.untouched, "editor_changed")
        # os.replace creates a new file identity. This verifies replacement, not
        # the OS syscall itself or crash durability.
        journey.qa.require(target[0][:2] != evidence.target[0][:2], "editor_replace")
        journey.qa.require(_directory(home, journey) == evidence.home_identity
                           and _directory(root, journey) == evidence.editor_identity, "editor_path")
        journey.within_budget(deadline)
    except (OSError, TypeError, ValueError, RuntimeError):
        raise journey.qa.Failure("editor_fixture") from None
