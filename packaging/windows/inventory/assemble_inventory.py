"""Validate and assemble the four hosted Windows install inventory cases.

Case input is bounded JSON only. This module never reads installed files or
accepts paths from the host except the four case.json files and fresh output.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path


AUTHOR = "OpenAI-Codex_SourceCode02"
SCHEMA_VERSION = 1
MAX_CASE_BYTES = 1_048_576
MAX_ENTRIES_PER_CASE = 2048
MAX_PATH_LENGTH = 512
MAX_RUN_ID = (1 << 63) - 1
REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

CASE_SPECS = (
    ("v100-setup", "v1.0.0", "setup"),
    ("v100-msi", "v1.0.0", "msi"),
    ("snapshot-setup", "Snapshot-v1.0.1", "setup"),
    ("snapshot-msi", "Snapshot-v1.0.1", "msi"),
)
CASE_NAMES = frozenset(item[0] for item in CASE_SPECS)
APP_ROOT = r"%LOCALAPPDATA%\Programs\ShadowPlayer"

START_MENU_ROOTS = (
    r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer",
    r"%PROGRAMS%\ShadowPlayer",
    r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer 1.0.0 Public Beta",
    r"%PROGRAMS%\ShadowPlayer 1.0.0 Public Beta",
)
SHORTCUTS = {
    "v1.0.0": (
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer 1.0.0 Public Beta\ShadowPlayer 1.0.0 Public Beta.lnk",
        r"%PROGRAMS%\ShadowPlayer 1.0.0 Public Beta\ShadowPlayer 1.0.0 Public Beta.lnk",
    ),
    "Snapshot-v1.0.1": (
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer\ShadowPlayer.lnk",
        r"%PROGRAMS%\ShadowPlayer\ShadowPlayer.lnk",
    ),
}


SENSITIVE_COMPONENT = re.compile(
    r"(?i)(?:^|[._ -])(?:\.?env|secret|secrets|credential|credentials|password|passwd|api[-_. ]?key|access[-_. ]?token|refresh[-_. ]?token|private[-_. ]?key)(?:$|[._ -])"
)
EXECUTOR_COMPONENT = re.compile(
    r"(?i)^(?:runner(?:admin)?|runner[-_][a-z0-9][a-z0-9_-]{0,63}|github[-_]?runner(?:[-_][a-z0-9][a-z0-9_-]{0,63})?)$"
)


class InventoryError(Exception):
    """A stable, non-sensitive validation failure."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise InventoryError(code)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("duplicate_json_key")
        result[key] = value
    return result


def _reject_constant(_value):
    _fail("invalid_json")


def _is_reparse(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & REPARSE_POINT
    )


def _check_no_reparse_components(path: Path) -> None:
    components = []
    current = path
    while True:
        components.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    for component in reversed(components):
        try:
            info = component.lstat()
        except OSError:
            _fail("input_path")
        if _is_reparse(info):
            _fail("reparse_path")


def _absolute_path(value: str | os.PathLike[str]) -> Path:
    try:
        raw = Path(value)
    except (TypeError, ValueError, OSError):
        _fail("input_path")
    if not raw.is_absolute() or ".." in raw.parts:
        _fail("input_path")
    try:
        return Path(os.path.abspath(os.fspath(raw)))
    except (TypeError, ValueError, OSError):
        _fail("input_path")


def _path_contains(parent: Path, child: Path) -> bool:
    try:
        parent_name = os.path.normcase(os.path.abspath(os.fspath(parent)))
        child_name = os.path.normcase(os.path.abspath(os.fspath(child)))
        return os.path.commonpath((parent_name, child_name)) == parent_name
    except (OSError, ValueError):
        return False


def _validate_case_layout(input_root: Path) -> None:
    try:
        info = input_root.lstat()
        if _is_reparse(info) or not stat.S_ISDIR(info.st_mode):
            _fail("input_layout")
        with os.scandir(input_root) as iterator:
            children = list(iterator)
    except InventoryError:
        raise
    except OSError:
        _fail("input_layout")
    if len(children) != len(CASE_SPECS):
        _fail("input_layout")
    names = set()
    for child in children:
        try:
            child_info = child.stat(follow_symlinks=False)
        except OSError:
            _fail("input_layout")
        if _is_reparse(child_info) or not stat.S_ISDIR(child_info.st_mode):
            _fail("input_layout")
        names.add(child.name)
        if child.name not in CASE_NAMES:
            _fail("input_layout")
    if names != CASE_NAMES:
        _fail("input_layout")


def _read_case(case_dir: Path) -> dict:
    case_path = case_dir / "case.json"
    try:
        with os.scandir(case_dir) as iterator:
            children = list(iterator)
        if len(children) != 1 or children[0].name != "case.json":
            _fail("case_layout")
        child_info = children[0].stat(follow_symlinks=False)
        if (_is_reparse(child_info) or not stat.S_ISREG(child_info.st_mode)
                or child_info.st_nlink != 1):
            _fail("case_file")
        if child_info.st_size < 1 or child_info.st_size > MAX_CASE_BYTES:
            _fail("case_size")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(case_path, flags)
        try:
            opened_info = os.fstat(descriptor)
            if (not stat.S_ISREG(opened_info.st_mode) or _is_reparse(opened_info)
                    or opened_info.st_nlink != 1):
                _fail("case_file")
            if (child_info.st_ino and opened_info.st_ino
                    and child_info.st_ino != opened_info.st_ino):
                _fail("case_file")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                payload = stream.read(MAX_CASE_BYTES + 1)
        finally:
            os.close(descriptor)
    except InventoryError:
        raise
    except OSError:
        _fail("case_file")
    if len(payload) > MAX_CASE_BYTES:
        _fail("case_size")
    try:
        text = payload.decode("utf-8", errors="strict")
        value = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except InventoryError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        _fail("invalid_json")
    if type(value) is not dict:
        _fail("case_schema")
    return value


def _valid_metadata(value) -> bool:
    return (
        type(value) is str
        and 1 <= len(value) <= 128
        and all(ord(character) >= 32 and ord(character) != 127 for character in value)
        and "\\" not in value
        and "/" not in value
        and ":" not in value
        and SENSITIVE_COMPONENT.search(value) is None
        and EXECUTOR_COMPONENT.fullmatch(value) is None
    )


def _validate_windows_path(value) -> str:
    if type(value) is not str or not value or len(value) > MAX_PATH_LENGTH:
        _fail("entry_path")
    if "/" in value or value.startswith("\\"):
        _fail("entry_path")
    parts = value.split("\\")
    if len(parts) < 2 or any(not part or part in (".", "..") for part in parts):
        _fail("entry_path")
    if any("%" in part for part in parts[1:]):
        _fail("entry_path")
    invalid = set('<>:"|?*')
    for part in parts:
        if (SENSITIVE_COMPONENT.search(part) is not None
                or EXECUTOR_COMPONENT.fullmatch(part) is not None):
            _fail("entry_path")
        if part.endswith((" ", ".")) or any(
            ord(character) < 32 or ord(character) == 127 or character in invalid
            for character in part
        ):
            _fail("entry_path")
        stem = part.split(".", 1)[0].casefold()
        if stem in {"con", "prn", "aux", "nul"} or re.fullmatch(
            r"(?:com|lpt)[1-9]", stem
        ):
            _fail("entry_path")
    folded = value.casefold()
    app_root = APP_ROOT.casefold()
    if folded == app_root or folded.startswith(app_root + "\\"):
        return value
    for root in START_MENU_ROOTS:
        root_folded = root.casefold()
        if folded == root_folded:
            return value
        if folded in {shortcut.casefold() for choices in SHORTCUTS.values() for shortcut in choices}:
            return value
    _fail("entry_path")


def _entry_location_kind(path: str, kind: str, tag: str) -> None:
    folded = path.casefold()
    app_root = APP_ROOT.casefold()
    shortcut_paths = {shortcut.casefold() for shortcut in SHORTCUTS[tag]}
    start_roots = {shortcut.rsplit("\\", 1)[0].casefold() for shortcut in SHORTCUTS[tag]}
    if kind == "directory":
        if folded == app_root or folded.startswith(app_root + "\\") or folded in start_roots:
            return
        _fail("entry_kind")
    if kind == "file":
        if folded.startswith(app_root + "\\") and not folded.endswith(".lnk"):
            return
        _fail("entry_kind")
    if kind == "shortcut" and folded in shortcut_paths:
        return
    _fail("entry_kind")


def _validate_entries(entries, tag: str) -> list[dict]:
    if type(entries) is not list or not entries or len(entries) > MAX_ENTRIES_PER_CASE:
        _fail("entries")
    expected_keys = {"path", "kind", "hidden", "system", "stage", "afterRemoval"}
    result = []
    seen_paths = set()
    for entry in entries:
        if type(entry) is not dict or set(entry) != expected_keys:
            _fail("entry_schema")
        path = _validate_windows_path(entry["path"])
        folded_path = path.casefold()
        if folded_path in seen_paths:
            _fail("duplicate_path")
        seen_paths.add(folded_path)
        kind = entry["kind"]
        if type(kind) is not str or kind not in {"file", "directory", "shortcut"}:
            _fail("entry_kind")
        _entry_location_kind(path, kind, tag)
        if type(entry["hidden"]) is not bool or type(entry["system"]) is not bool:
            _fail("entry_flags")
        stage = entry["stage"]
        if type(stage) is not str or stage not in {"installed", "firstRun"}:
            _fail("entry_stage")
        after_removal = entry["afterRemoval"]
        if type(after_removal) is not str or after_removal not in {
            "removed", "retained", "changed", "unknown"
        }:
            _fail("entry_removal")
        result.append({
            "path": path,
            "kind": kind,
            "hidden": entry["hidden"],
            "system": entry["system"],
            "stage": stage,
            "afterRemoval": after_removal,
        })
    by_path = {entry["path"].casefold(): entry for entry in result}
    for entry in result:
        parent = entry["path"].rsplit("\\", 1)[0]
        while "\\" in parent:
            parent = parent.rsplit("\\", 1)[0]
            ancestor = by_path.get(parent.casefold())
            if ancestor is not None and ancestor["kind"] != "directory":
                _fail("entry_kind")
    required = {
        (APP_ROOT.casefold(), "directory", "installed"),
        ((APP_ROOT + r"\ShadowPlayer.exe").casefold(), "file", "installed"),
    }
    present = {(entry["path"].casefold(), entry["kind"], entry["stage"]) for entry in result}
    matching_shortcuts = [
        shortcut for shortcut in SHORTCUTS[tag]
        if (shortcut.casefold(), "shortcut", "installed") in present
    ]
    if len(matching_shortcuts) != 1:
        _fail("required_entry")
    shortcut_parent = matching_shortcuts[0].rsplit("\\", 1)[0]
    required.add((shortcut_parent.casefold(), "directory", "installed"))
    if not required.issubset(present):
        _fail("required_entry")
    result.sort(key=lambda item: item["path"].casefold())
    return result


def _payload_signature(entries: list[dict]) -> tuple:
    """Compare Windows installed payload case-insensitively, excluding removal observations and first-run state."""
    return tuple(sorted(
        (entry["path"].casefold(), entry["kind"], entry["hidden"], entry["system"])
        for entry in entries
        if entry["stage"] == "installed"
    ))


def _validate_input_build(case: dict, tag: str, kind: str,
                          expected_hash: str, run_id: int, commit: str) -> list[dict]:
    if set(case) != {"schemaVersion", "modifiedBy", "builds"}:
        _fail("case_schema")
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != SCHEMA_VERSION:
        _fail("case_schema")
    if not _valid_metadata(case["modifiedBy"]):
        _fail("case_schema")
    builds = case["builds"]
    if type(builds) is not list or len(builds) != 1:
        _fail("case_schema")
    build = builds[0]
    expected = {"tag", "kind", "sha256", "runId", "commit", "entries"}
    if type(build) is not dict or set(build) != expected:
        _fail("build_schema")
    if build["tag"] != tag or build["kind"] != kind:
        _fail("build_identity")
    if (type(build["sha256"]) is not str
            or re.fullmatch(r"[0-9a-f]{64}", build["sha256"]) is None
            or build["sha256"] != expected_hash):
        _fail("build_hash")
    if type(build["runId"]) is not int or build["runId"] != run_id:
        _fail("build_run")
    if type(build["commit"]) is not str or build["commit"] != commit:
        _fail("build_commit")
    return _validate_entries(build["entries"], tag)


def _parse_run_id(value: str) -> int:
    if type(value) is not str or re.fullmatch(r"[1-9][0-9]{0,18}", value) is None:
        _fail("arguments")
    result = int(value)
    if result > MAX_RUN_ID:
        _fail("arguments")
    return result


def _validate_hashes(hashes: dict[str, str]) -> dict[str, str]:
    if type(hashes) is not dict or set(hashes) != CASE_NAMES:
        _fail("arguments")
    result = {}
    for name, digest in hashes.items():
        if type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            _fail("arguments")
        result[name] = digest
    return result


def build_inventory(input_root: str | os.PathLike[str], *, run_id: str,
                    commit: str, hashes: dict[str, str]) -> dict:
    """Return a stable validated document without writing any file."""
    parsed_run_id = _parse_run_id(run_id)
    if type(commit) is not str or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        _fail("arguments")
    expected_hashes = _validate_hashes(hashes)
    root = _absolute_path(input_root)
    _check_no_reparse_components(root)
    _validate_case_layout(root)
    outputs = []
    payloads = {}
    for folder, tag, kind in CASE_SPECS:
        case = _read_case(root / folder)
        entries = _validate_input_build(
            case, tag, kind, expected_hashes[folder], parsed_run_id, commit
        )
        payloads[(tag, kind)] = entries
        outputs.append({
            "tag": tag,
            "kind": kind,
            "sha256": expected_hashes[folder],
            "runId": parsed_run_id,
            "commit": commit,
            "entries": entries,
        })
    for tag in ("v1.0.0", "Snapshot-v1.0.1"):
        if _payload_signature(payloads[(tag, "setup")]) != _payload_signature(
                payloads[(tag, "msi")]):
            _fail("case_payload_mismatch")
    return {"schemaVersion": SCHEMA_VERSION, "modifiedBy": AUTHOR, "builds": outputs}


def write_inventory(output_path: str | os.PathLike[str], document: dict,
                    input_root: str | os.PathLike[str]) -> None:
    """Write a UTF-8 LF document to a fresh path using exclusive creation."""
    output = _absolute_path(output_path)
    root = _absolute_path(input_root)
    if _path_contains(root, output):
        _fail("output_path")
    parent = output.parent
    _check_no_reparse_components(parent)
    if not parent.is_dir() or os.path.lexists(output):
        _fail("output_path")
    try:
        payload = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
        descriptor = os.open(
            output,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except InventoryError:
        raise
    except (OSError, UnicodeError, TypeError, ValueError):
        _fail("output_write")


class _FixedArgumentParser(argparse.ArgumentParser):
    def error(self, _message):
        _fail("arguments")


def _parser() -> argparse.ArgumentParser:
    parser = _FixedArgumentParser(description="Assemble validated installed-file cases.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--v100-setup", required=True)
    parser.add_argument("--v100-msi", required=True)
    parser.add_argument("--snapshot-setup", required=True)
    parser.add_argument("--snapshot-msi", required=True)
    return parser


def main(argv=None) -> int:
    try:
        arguments = _parser().parse_args(argv)
        hashes = {
            "v100-setup": arguments.v100_setup,
            "v100-msi": arguments.v100_msi,
            "snapshot-setup": arguments.snapshot_setup,
            "snapshot-msi": arguments.snapshot_msi,
        }
        document = build_inventory(
            arguments.input,
            run_id=arguments.run_id,
            commit=arguments.commit,
            hashes=hashes,
        )
        write_inventory(arguments.output, document, arguments.input)
    except InventoryError as error:
        print(f"INSTALLED_INVENTORY_REJECTED code={error.code}", file=sys.stderr)
        return 2
    print("INSTALLED_INVENTORY_OK builds=4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_SourceCode02
