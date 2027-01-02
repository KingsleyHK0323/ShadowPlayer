"""Verify a complete, bounded ShadowPlayer GitHub Pages artifact."""

# Modified by: OpenAI-Codex_verify_pages45
# Modified by: OpenAI-Codex_GitHubREPOManager02

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping, Sequence

import metrics
import pages_output
import release_data
import release_notes
import sbom


MODIFIED_BY = "OpenAI-Codex_verify_pages45"
EXPECTED_LOCALES = frozenset(
    {
        "ar", "de", "en", "es", "fr", "hi", "id", "it", "ja", "ko",
        "pl", "pt-BR", "ru", "th", "tr", "vi", "zh-Hans", "zh-Hant",
    }
)
REQUIRED_EXTRA_FILES = frozenset(
    {
        "data/latest-release.json",
        "data/releases.json",
        "data/changes.json",
        "version.json",
        "releases.atom",
        "data/tests.json",
        "docs/sbom.cdx.json",
    }
)
EXTRA_FILE_LIMITS = {
    "data/latest-release.json": 1024 * 1024,
    "data/releases.json": 4 * 1024 * 1024,
    "data/changes.json": 4 * 1024 * 1024,
    "version.json": 1024 * 1024,
    "releases.atom": 4 * 1024 * 1024,
    "data/tests.json": 1024 * 1024,
    "docs/sbom.cdx.json": sbom.MAX_BOM_BYTES,
}
MAX_EXTRA_TOTAL_BYTES = 16 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_TREE_ENTRIES = pages_output.MAX_FILES + len(REQUIRED_EXTRA_FILES) + 256
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
MODIFIED_BY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
RUN_URL_RE = re.compile(
    r"https://github\.com/KingsleyHK0323/ShadowPlayer/actions/runs/[1-9][0-9]*\Z"
)
UTC_TIMESTAMP_RE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?Z\Z"
)
SBOM_TIMESTAMP_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
VTT_HEADER_RE = re.compile(r"WEBVTT(?:[ \t].*)?\Z")
VTT_TIMING_RE = re.compile(
    r"^(?P<start>(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3})"
    r"[ \t]+-->[ \t]+"
    r"(?P<end>(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3})"
    r"(?:[ \t]+[^\r\n]*)?$"
)


class VerificationError(ValueError):
    """A fixed, non-sensitive verification failure."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class VerificationReport:
    source_commit: str
    website_commit: str
    file_count: int
    total_bytes: int
    document_count: int


def _reparse(info: os.stat_result) -> bool:
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & flag)


def _assert_no_reparse_chain(path: Path, *, required: bool) -> None:
    absolute = Path(os.path.abspath(os.fspath(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            if required:
                raise VerificationError("path_missing") from None
            return
        except OSError:
            raise VerificationError("path_unavailable") from None
        if _reparse(info):
            raise VerificationError("reparse_not_allowed")


def _path_within(path: Path, root: Path) -> bool:
    candidate = os.path.normcase(os.path.abspath(os.fspath(path)))
    boundary = os.path.normcase(os.path.abspath(os.fspath(root)))
    try:
        return os.path.commonpath((candidate, boundary)) == boundary
    except ValueError:
        return False


def _validate_roots(out: Path, source: Path, site: Path) -> tuple[Path, Path, Path]:
    if not out.is_absolute() or not source.is_absolute() or not site.is_absolute():
        raise VerificationError("paths_must_be_absolute")
    if any(".." in path.parts for path in (out, source, site)):
        raise VerificationError("path_traversal_not_allowed")
    for path in (source, site, out):
        _assert_no_reparse_chain(path, required=True)
        try:
            info = os.lstat(path)
        except OSError:
            raise VerificationError("path_unavailable") from None
        if not stat.S_ISDIR(info.st_mode) or _reparse(info):
            raise VerificationError("directory_required")
    try:
        source_root = source.resolve(strict=True)
        site_root = site.resolve(strict=True)
        output_root = out.resolve(strict=True)
    except OSError:
        raise VerificationError("path_unavailable") from None
    if os.path.normcase(os.fspath(source_root)) == os.path.normcase(os.fspath(site_root)):
        raise VerificationError("checkouts_must_be_separate")
    if any(
        _path_within(output_root, root) or _path_within(root, output_root)
        for root in (source_root, site_root)
    ):
        raise VerificationError("output_boundary_invalid")
    return output_root, source_root, site_root


def _dummy_plan_path(out: Path) -> Path:
    if not out.name:
        raise VerificationError("output_path_invalid")
    stem = "." + out.name + ".verify-plan"
    for index in range(1000):
        name = stem if index == 0 else f"{stem}-{index}"
        candidate = out.parent / name
        if not os.path.lexists(candidate):
            return candidate
    raise VerificationError("plan_path_unavailable")


def _unique_object(pairs: Sequence[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise VerificationError("json_duplicate_key")
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> None:
    raise VerificationError("json_non_finite_value")


def _json_bytes(raw: bytes) -> object:
    try:
        return json.loads(
            raw.decode("utf-8-sig", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except VerificationError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise VerificationError("json_invalid") from None


def _stat_fingerprint(info: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (
        int(getattr(info, "st_dev", 0)),
        int(getattr(info, "st_ino", 0)),
        int(info.st_size),
        int(getattr(info, "st_mtime_ns", int(info.st_mtime * 1_000_000_000))),
        int(getattr(info, "st_ctime_ns", int(info.st_ctime * 1_000_000_000))),
        int(getattr(info, "st_nlink", 1)),
    )


def _open_regular(path: Path, limit: int) -> tuple[int, os.stat_result]:
    _assert_no_reparse_chain(path, required=True)
    try:
        before = os.lstat(path)
    except OSError:
        raise VerificationError("file_unavailable") from None
    if not stat.S_ISREG(before.st_mode) or _reparse(before):
        raise VerificationError("regular_file_required")
    if getattr(before, "st_nlink", 1) != 1:
        raise VerificationError("hardlink_not_allowed")
    if before.st_size < 0 or before.st_size > limit:
        raise VerificationError("file_size_invalid")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = -1
    try:
        descriptor = os.open(os.fspath(path), flags)
        opened = os.fstat(descriptor)
    except OSError:
        if descriptor >= 0:
            os.close(descriptor)
        raise VerificationError("file_open_failed") from None
    if (
        not stat.S_ISREG(opened.st_mode)
        or _reparse(opened)
        or getattr(opened, "st_nlink", 1) != 1
        or _stat_fingerprint(before) != _stat_fingerprint(opened)
    ):
        os.close(descriptor)
        raise VerificationError("file_changed_during_check")
    return descriptor, before


def _read_regular(path: Path, limit: int) -> bytes:
    descriptor, before = _open_regular(path, limit)
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = os.read(descriptor, min(1024 * 1024, limit + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise VerificationError("file_size_invalid")
            chunks.append(chunk)
        after = os.fstat(descriptor)
    except OSError:
        raise VerificationError("file_read_failed") from None
    finally:
        os.close(descriptor)
    if total != before.st_size or _stat_fingerprint(before) != _stat_fingerprint(after):
        raise VerificationError("file_changed_during_check")
    return b"".join(chunks)


def _hash_regular(path: Path, limit: int) -> tuple[int, str]:
    descriptor, before = _open_regular(path, limit)
    digest = hashlib.sha256()
    total = 0
    try:
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise VerificationError("file_size_invalid")
            digest.update(chunk)
        after = os.fstat(descriptor)
    except OSError:
        raise VerificationError("file_read_failed") from None
    finally:
        os.close(descriptor)
    if total != before.st_size or _stat_fingerprint(before) != _stat_fingerprint(after):
        raise VerificationError("file_changed_during_check")
    return total, digest.hexdigest()


def _scan_tree(root: Path) -> tuple[dict[str, os.stat_result], dict[str, os.stat_result]]:
    files: dict[str, os.stat_result] = {}
    directories: dict[str, os.stat_result] = {}
    folded: set[str] = set()
    stack: list[tuple[Path, str]] = [(root, "")]
    entries = 0
    while stack:
        parent, prefix = stack.pop()
        try:
            with os.scandir(parent) as iterator:
                children = sorted(iterator, key=lambda item: item.name)
        except OSError:
            raise VerificationError("output_directory_unreadable") from None
        for child in children:
            relative = child.name if not prefix else prefix + "/" + child.name
            entries += 1
            if entries > MAX_TREE_ENTRIES or not pages_output.is_safe_relative_path(relative):
                raise VerificationError("output_inventory_invalid")
            folded_path = relative.casefold()
            if folded_path in folded:
                raise VerificationError("output_case_collision")
            folded.add(folded_path)
            try:
                info = os.lstat(child.path)
            except OSError:
                raise VerificationError("output_entry_unavailable") from None
            if _reparse(info):
                raise VerificationError("reparse_not_allowed")
            if stat.S_ISDIR(info.st_mode):
                directories[relative] = info
                stack.append((Path(child.path), relative))
            elif stat.S_ISREG(info.st_mode):
                if getattr(info, "st_nlink", 1) != 1:
                    raise VerificationError("hardlink_not_allowed")
                files[relative] = info
            else:
                raise VerificationError("output_entry_type_invalid")
    return files, directories


def _parent_directories(paths: Iterable[str]) -> set[str]:
    result: set[str] = set()
    for value in paths:
        parent = PurePosixPath(value).parent
        while parent.as_posix() != ".":
            result.add(parent.as_posix())
            parent = parent.parent
    return result


def _verify_inventory(
    output: Path,
    plans: Sequence[pages_output.FilePlan],
    files: Mapping[str, os.stat_result],
    directories: Mapping[str, os.stat_result],
) -> tuple[dict[str, pages_output.FilePlan], int]:
    by_path: dict[str, pages_output.FilePlan] = {}
    folded: set[str] = set()
    planned_total = 0
    for plan in plans:
        if (
            not pages_output.is_safe_relative_path(plan.destination)
            or plan.destination.casefold() in folded
            or isinstance(plan.size, bool)
            or not isinstance(plan.size, int)
            or plan.size < 0
            or not isinstance(plan.sha256, str)
            or SHA256_RE.fullmatch(plan.sha256) is None
        ):
            raise VerificationError("baseline_plan_invalid")
        folded.add(plan.destination.casefold())
        by_path[plan.destination] = plan
        planned_total += plan.size

    planned_paths = set(by_path)
    if planned_paths.intersection(REQUIRED_EXTRA_FILES):
        raise VerificationError("generated_path_conflict")
    expected_files = planned_paths | set(REQUIRED_EXTRA_FILES)
    if set(files) != expected_files:
        raise VerificationError("output_file_set_mismatch")
    expected_directories = _parent_directories(expected_files)
    if set(directories) != expected_directories:
        raise VerificationError("output_directory_set_mismatch")

    extra_total = sum(files[path].st_size for path in REQUIRED_EXTRA_FILES)
    if extra_total > MAX_EXTRA_TOTAL_BYTES:
        raise VerificationError("generated_data_too_large")
    if planned_total + extra_total > pages_output.MAX_TOTAL_BYTES + MAX_EXTRA_TOTAL_BYTES:
        raise VerificationError("output_too_large")
    for path in REQUIRED_EXTRA_FILES:
        info = files[path]
        if info.st_size < 0 or info.st_size > EXTRA_FILE_LIMITS[path]:
            raise VerificationError("generated_file_size_invalid")
    return by_path, planned_total + extra_total


def _verify_preview_inventory(paths: set[str]) -> None:
    """Check the optional preview bundle without changing the canonical page inventory."""
    required = pages_output.PREVIEW_PAGES | pages_output.PREVIEW_ASSETS
    actual = {
        path for path in paths
        if path.startswith("app-ui/preview/") or path == "app-ui/preview-entry.js"
    }
    if actual and (actual != required or pages_output.PREVIEW_BRAND not in paths):
        raise VerificationError("preview_inventory_mismatch")


def _read_json_file(output: Path, relative: str, limit: int = MAX_JSON_BYTES) -> object:
    return _json_bytes(_read_regular(output.joinpath(*PurePosixPath(relative).parts), limit))


def _expect_mapping(value: object, keys: Iterable[str], code: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise VerificationError(code)
    return value


def _locale_paths(files: Iterable[str], directory: str) -> dict[str, str]:
    prefix = directory + "/"
    result: dict[str, str] = {}
    for relative in files:
        if not relative.startswith(prefix):
            continue
        suffix = relative[len(prefix) :]
        if "/" in suffix:
            raise VerificationError("locale_path_invalid")
        if not suffix.endswith(".json"):
            raise VerificationError("locale_path_invalid")
        locale = suffix[:-5]
        if not locale or locale in result:
            raise VerificationError("locale_path_invalid")
        result[locale] = relative
    return result


def _message_map(value: object, locale: str, code: str) -> dict[str, str]:
    if not isinstance(value, dict) or not value:
        raise VerificationError(code)
    result: dict[str, str] = {}
    for key, text in value.items():
        if not isinstance(key, str) or not key or not isinstance(text, str) or not text.strip():
            raise VerificationError(code)
        result[key] = text
    return result


def _validate_locale_files(
    output: Path,
    files: Iterable[str],
    directory: str,
    *,
    require_status: bool,
) -> set[str]:
    paths = _locale_paths(files, directory)
    if set(paths) != EXPECTED_LOCALES:
        raise VerificationError("locale_inventory_incomplete")
    common_keys: set[str] | None = None
    for locale in sorted(EXPECTED_LOCALES):
        document = _read_json_file(output, paths[locale])
        if not isinstance(document, dict) or document.get("locale") != locale:
            raise VerificationError("locale_document_invalid")
        if require_status:
            schema = document.get("schemaVersion")
            status = document.get("status")
            if type(schema) is not int or schema != 1:
                raise VerificationError("locale_schema_invalid")
            expected_status = "source-complete" if locale == "en" else "translated"
            if status != expected_status:
                raise VerificationError("locale_status_invalid")
        messages = _message_map(document.get("messages"), locale, "locale_messages_invalid")
        keys = set(messages)
        if common_keys is None:
            common_keys = keys
        elif keys != common_keys:
            raise VerificationError("locale_key_set_mismatch")
    if not common_keys:
        raise VerificationError("locale_key_set_empty")
    return common_keys


def _validate_nested_locale_strings(output: Path, relative: str) -> None:
    document = _read_json_file(output, relative)
    if not isinstance(document, dict) or type(document.get("version")) is not int or document["version"] != 1:
        raise VerificationError("locale_strings_schema_invalid")
    if not isinstance(document.get("modifiedBy"), str) or not document["modifiedBy"].strip():
        raise VerificationError("locale_strings_metadata_invalid")
    messages = document.get("messages")
    if not isinstance(messages, dict) or set(messages) != EXPECTED_LOCALES:
        raise VerificationError("locale_strings_inventory_incomplete")
    shared: set[str] | None = None
    for locale in sorted(EXPECTED_LOCALES):
        localized = _message_map(messages[locale], locale, "locale_strings_messages_invalid")
        keys = set(localized)
        if shared is None:
            shared = keys
        elif keys != shared:
            raise VerificationError("locale_strings_key_set_mismatch")
    if not shared:
        raise VerificationError("locale_strings_key_set_empty")


def _timestamp_ms(value: str) -> int:
    parts = value.split(":")
    if len(parts) == 2:
        hours, minutes, final = 0, int(parts[0]), parts[1]
    elif len(parts) == 3:
        hours, minutes, final = int(parts[0]), int(parts[1]), parts[2]
    else:
        raise VerificationError("caption_timestamp_invalid")
    seconds_text, milliseconds_text = final.split(".", 1)
    seconds = int(seconds_text)
    milliseconds = int(milliseconds_text)
    if minutes > 59 or seconds > 59 or len(milliseconds_text) != 3:
        raise VerificationError("caption_timestamp_invalid")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds


def _vtt_timings(raw: bytes) -> tuple[tuple[int, int], ...]:
    try:
        text = raw.decode("utf-8-sig", errors="strict").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        raise VerificationError("caption_encoding_invalid") from None
    if "\x00" in text:
        raise VerificationError("caption_content_invalid")
    lines = text.split("\n")
    if not lines or VTT_HEADER_RE.fullmatch(lines[0]) is None:
        raise VerificationError("caption_header_invalid")
    blocks = re.split(r"\n[ \t]*\n+", text)
    if len(blocks) < 2:
        raise VerificationError("caption_cues_missing")
    result: list[tuple[int, int]] = []
    for block in blocks[1:]:
        block_lines = block.splitlines()
        if not block_lines or not any(line.strip() for line in block_lines):
            continue
        first = block_lines[0].strip()
        if (
            first == "NOTE"
            or first.startswith(("NOTE ", "NOTE\t"))
            or first in {"STYLE", "REGION"}
        ):
            continue
        timing_line: str | None = None
        if "-->" in first:
            timing_line = first
        elif len(block_lines) > 1 and "-->" in block_lines[1]:
            timing_line = block_lines[1].strip()
        if timing_line is None:
            raise VerificationError("caption_timing_missing")
        match = VTT_TIMING_RE.fullmatch(timing_line)
        if match is None:
            raise VerificationError("caption_timing_invalid")
        start = _timestamp_ms(match.group("start"))
        end = _timestamp_ms(match.group("end"))
        if end <= start:
            raise VerificationError("caption_range_invalid")
        result.append((start, end))
    if not result or any(result[index][0] < result[index - 1][0] for index in range(1, len(result))):
        raise VerificationError("caption_cues_invalid")
    return tuple(result)


def _validate_film_strings(output: Path, files: set[str]) -> None:
    _validate_nested_locale_strings(output, "assets/film-strings.json")
    for relative in ("assets/release-strings.json", "assets/installed-files-strings.json"):
        if relative in files:
            _validate_nested_locale_strings(output, relative)


def _validate_captions(output: Path, files: set[str], locale_codes: set[str]) -> int:
    manifest = _read_json_file(output, "videos/manifest.json", pages_output.MAX_VIDEO_MANIFEST_BYTES)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("videos"), list):
        raise VerificationError("video_manifest_invalid")
    by_id: dict[str, Mapping[str, object]] = {}
    for entry in manifest["videos"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise VerificationError("video_manifest_invalid")
        if entry["id"] in by_id:
            raise VerificationError("video_manifest_duplicate_id")
        by_id[entry["id"]] = entry

    film_ids = set(pages_output.FILM_CAPTION_IDS)
    if not film_ids.issubset(by_id) or locale_codes != set(EXPECTED_LOCALES):
        raise VerificationError("caption_inventory_incomplete")
    expected_localized = {
        f"assets/film-captions/{film_id}/{locale}.vtt"
        for film_id in film_ids
        for locale in locale_codes
        if locale != "en"
    }
    actual_localized = {path for path in files if path.startswith("assets/film-captions/")}
    if actual_localized != expected_localized or len(actual_localized) != 68:
        raise VerificationError("caption_inventory_incomplete")

    for film_id in sorted(film_ids):
        manifest_vtt = by_id[film_id].get("vtt")
        if not isinstance(manifest_vtt, str) or not manifest_vtt:
            raise VerificationError("caption_master_missing")
        master = manifest_vtt if manifest_vtt.startswith("videos/") else "videos/" + manifest_vtt
        if not pages_output.is_safe_relative_path(master) or master not in files:
            raise VerificationError("caption_master_missing")
        master_timing = _vtt_timings(_read_regular(output / Path(*PurePosixPath(master).parts), pages_output.MAX_VIDEO_CAPTION_BYTES))
        for locale in sorted(locale_codes - {"en"}):
            relative = f"assets/film-captions/{film_id}/{locale}.vtt"
            localized = _vtt_timings(
                _read_regular(output / Path(*PurePosixPath(relative).parts), pages_output.MAX_VIDEO_CAPTION_BYTES)
            )
            if localized != master_timing:
                raise VerificationError("caption_timing_mismatch")
    return len(actual_localized)


def _validate_changes(document: object, releases: Sequence[Mapping[str, object]]) -> None:
    payload = _expect_mapping(
        document,
        ("schemaVersion", "modifiedBy", "releases"),
        "change_metadata_invalid",
    )
    if type(payload["schemaVersion"]) is not int or payload["schemaVersion"] != 1:
        raise VerificationError("change_schema_invalid")
    if payload["modifiedBy"] != release_notes.AUTHOR:
        raise VerificationError("change_author_invalid")
    rows = payload["releases"]
    if not isinstance(rows, list):
        raise VerificationError("change_list_invalid")
    by_tag = {item["tag"]: item for item in releases}
    tags: set[str] = set()
    for row in rows:
        item = _expect_mapping(
            row,
            ("tag", "url", "publishedAt", "summary", "commits"),
            "change_record_invalid",
        )
        tag = item["tag"]
        if not isinstance(tag, str) or tag not in by_tag or tag in tags:
            raise VerificationError("change_release_mismatch")
        tags.add(tag)
        release = by_tag[tag]
        if item["url"] != release["url"] or item["publishedAt"] != release["publishedAt"]:
            raise VerificationError("change_release_mismatch")
        if not isinstance(item["summary"], str) or not item["summary"].strip():
            raise VerificationError("change_summary_invalid")
        commits = item["commits"]
        if not isinstance(commits, list):
            raise VerificationError("change_commits_invalid")
        seen: set[str] = set()
        for commit in commits:
            record = _expect_mapping(commit, ("sha", "category"), "change_commit_invalid")
            sha = record["sha"]
            category = record["category"]
            if (
                not isinstance(sha, str)
                or COMMIT_RE.fullmatch(sha) is None
                or sha in seen
                or not isinstance(category, str)
                or category not in release_notes.CATEGORY_LABELS
            ):
                raise VerificationError("change_commit_invalid")
            seen.add(sha)
        if commits:
            expected_summary = release_notes._summary(
                commits,
                "No conventional commits were found between the known release tags.",
            )
            if item["summary"] != expected_summary:
                raise VerificationError("change_summary_invalid")
        elif item["summary"] not in {
            "No earlier published release tag is available for comparison.",
            "Release comparison is unavailable because a required Git tag could not be read.",
            "No conventional commits were found between the known release tags.",
        }:
            raise VerificationError("change_summary_invalid")
    if tags != set(by_tag):
        raise VerificationError("change_release_mismatch")


def _validate_release_outputs(output: Path) -> None:
    latest_doc = _read_json_file(output, "data/latest-release.json")
    releases_doc = _read_json_file(output, "data/releases.json")
    version_doc = _read_json_file(output, "version.json")
    changes_doc = _read_json_file(output, "data/changes.json")
    try:
        latest, ordered_releases = release_notes.load_release_inputs(output)
    except (OSError, release_notes.ReleaseNotesError, UnicodeError, ValueError):
        raise VerificationError("release_inputs_invalid") from None

    latest_record = _expect_mapping(latest_doc, release_notes.LATEST_FIELDS, "latest_release_invalid")
    release_list = _expect_mapping(
        releases_doc,
        ("schemaVersion", "modifiedBy", "releases"),
        "release_list_invalid",
    )
    if (
        type(latest_record["schemaVersion"]) is not int
        or latest_record["schemaVersion"] != release_data.SCHEMA_VERSION
        or latest_record["modifiedBy"] != release_data.MODIFIED_BY
        or type(release_list["schemaVersion"]) is not int
        or release_list["schemaVersion"] != release_data.SCHEMA_VERSION
        or release_list["modifiedBy"] != release_data.MODIFIED_BY
    ):
        raise VerificationError("release_metadata_invalid")
    if {key: latest_record[key] for key in release_notes.RELEASE_FIELDS} != latest:
        raise VerificationError("release_latest_inconsistent")

    raw_releases = release_list["releases"]
    if not isinstance(raw_releases, list):
        raise VerificationError("release_list_invalid")
    if latest["available"] and not any(
        isinstance(item, dict) and item.get("tag") == latest["tag"] for item in raw_releases
    ):
        raise VerificationError("release_latest_missing_from_list")

    version_record = _expect_mapping(
        version_doc,
        set(latest_record) | {"downloadUrl", "sha256"} | ({"linuxAssets"} if isinstance(version_doc, dict) and "linuxAssets" in version_doc else set()),
        "version_metadata_invalid",
    )
    if any(version_record[key] != latest_record[key] for key in latest_record):
        raise VerificationError("version_latest_inconsistent")
    setup = next(
        (asset for asset in latest["assets"] if asset["kind"] == "setup"),
        None,
    )
    if latest["verified"] and latest["channel"] in {"release", "snapshot"} and setup is not None:
        expected_url, expected_hash = setup["url"], setup["sha256"]
    else:
        expected_url, expected_hash = None, None
    if version_record["downloadUrl"] != expected_url or version_record["sha256"] != expected_hash:
        raise VerificationError("version_download_inconsistent")

    # OpenAI-Codex_SourceCode03: Require both published platform groups for 1.1.1.
    if latest["tag"] == release_data.SNAPSHOT_111_TAG:
        pin = release_data.SNAPSHOT_111_RELEASE
        expected = list(pin["windowsAssets"])
        actual = latest["assets"]
        if (
            latest["version"] != pin["version"] or latest["channel"] != pin["channel"]
            or latest["verified"] is not True or "linuxAssets" not in version_record
            or not isinstance(actual, list) or len(actual) != len(expected)
            or any(not isinstance(a, dict) or set(a) != set(e)
                   or any(type(a[k]) is not type(v) or a[k] != v for k, v in e.items())
                   for a, e in zip(actual, expected))
        ):
            raise VerificationError("version_snapshot_assets_invalid")

    # OpenAI-Codex_SourceCode03: Permit only the complete pinned snapshot group.
    if "linuxAssets" in version_record:
        pin = (release_data.SNAPSHOT_111_RELEASE if latest["tag"] == release_data.SNAPSHOT_111_TAG
               else release_data.SNAPSHOT_110_LINUX_RELEASE)
        assets = version_record["linuxAssets"]
        if (
            latest["tag"] != pin["tag"] or latest["version"] != pin["version"]
            or latest["channel"] != pin["channel"] or latest["verified"] is not True
            or not isinstance(assets, list) or len(assets) != len(pin["linuxAssets"])
        ):
            raise VerificationError("version_linux_assets_invalid")
        for actual, expected in zip(assets, pin["linuxAssets"]):
            if (
                not isinstance(actual, dict) or set(actual) != set(expected)
                or type(actual.get("size")) is not int
                or any(type(actual[key]) is not type(value) or actual[key] != value for key, value in expected.items())
            ):
                raise VerificationError("version_linux_assets_invalid")

    _validate_changes(changes_doc, ordered_releases)
    try:
        expected_atom = release_data._atom_bytes(raw_releases)
    except (KeyError, TypeError, ValueError):
        raise VerificationError("release_feed_invalid") from None
    if _read_regular(output / "releases.atom", EXTRA_FILE_LIMITS["releases.atom"]) != expected_atom:
        raise VerificationError("release_feed_inconsistent")


def _parse_utc(value: str) -> datetime | None:
    if UTC_TIMESTAMP_RE.fullmatch(value) is None:
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        return None
    return parsed


def _validate_test_metrics(document: object) -> None:
    payload = _expect_mapping(
        document,
        (
            "schemaVersion", "modifiedBy", "available", "runUrl", "commit",
            "conclusion", "completedAt", "passed", "skipped", "failed", "durationSeconds",
        ),
        "test_metadata_invalid",
    )
    if type(payload["schemaVersion"]) is not int or payload["schemaVersion"] != 1:
        raise VerificationError("test_schema_invalid")
    if payload["modifiedBy"] != metrics.MODIFIED_BY or type(payload["available"]) is not bool:
        raise VerificationError("test_metadata_invalid")
    fields = ("runUrl", "commit", "conclusion", "completedAt", "passed", "skipped", "failed", "durationSeconds")
    if not payload["available"]:
        if any(payload[field] is not None for field in fields):
            raise VerificationError("unavailable_test_metadata_invalid")
        return
    run_url = payload["runUrl"]
    commit = payload["commit"]
    conclusion = payload["conclusion"]
    completed_at = payload["completedAt"]
    if (
        not isinstance(run_url, str)
        or RUN_URL_RE.fullmatch(run_url) is None
        or not isinstance(commit, str)
        or re.fullmatch(r"[0-9a-f]{40}\Z", commit) is None
        or not isinstance(conclusion, str)
        or conclusion not in metrics._ALLOWED_CONCLUSIONS
        or not isinstance(completed_at, str)
        or _parse_utc(completed_at) is None
    ):
        raise VerificationError("test_run_metadata_invalid")
    counts = [payload[name] for name in ("passed", "skipped", "failed")]
    if not all(value is None for value in counts) and not all(
        type(value) is int and value >= 0 for value in counts
    ):
        raise VerificationError("test_counts_invalid")
    duration = payload["durationSeconds"]
    if duration is not None and (
        type(duration) not in (int, float)
        or duration < 0
        or (type(duration) is float and not math.isfinite(duration))
    ):
        raise VerificationError("test_duration_invalid")


def _validate_sbom(output: Path, source: Path, source_commit: str) -> None:
    raw = _read_regular(output / "docs" / "sbom.cdx.json", sbom.MAX_BOM_BYTES)
    document = _json_bytes(raw)
    if not isinstance(document, dict):
        raise VerificationError("sbom_invalid")
    metadata = document.get("metadata")
    component = metadata.get("component") if isinstance(metadata, dict) else None
    timestamp = metadata.get("timestamp") if isinstance(metadata, dict) else None
    if (
        not isinstance(component, dict)
        or not isinstance(timestamp, str)
        or SBOM_TIMESTAMP_RE.fullmatch(timestamp) is None
        or _parse_utc(timestamp) is None
    ):
        raise VerificationError("sbom_invalid")
    try:
        expected = sbom.build_bom(source, timestamp=timestamp)
        if expected["metadata"]["component"]["version"] != source_commit:
            raise VerificationError("sbom_source_commit_mismatch")
        expected_raw = sbom.render_bom(expected)
    except VerificationError:
        raise
    except (OSError, sbom.SbomError, KeyError, TypeError, ValueError):
        raise VerificationError("sbom_rebuild_failed") from None
    if raw != expected_raw:
        raise VerificationError("sbom_content_mismatch")


def _validate_generated_outputs(output: Path, files: set[str], source: Path, source_commit: str) -> None:
    if not REQUIRED_EXTRA_FILES.issubset(files):
        raise VerificationError("generated_outputs_incomplete")
    _validate_release_outputs(output)
    _validate_test_metrics(_read_json_file(output, "data/tests.json", EXTRA_FILE_LIMITS["data/tests.json"]))
    _validate_sbom(output, source, source_commit)


def verify_output(out: Path, source: Path, site: Path) -> VerificationReport:
    """Compare an existing output directory with a freshly rebuilt source plan."""
    output_root, source_root, site_root = _validate_roots(out, source, site)
    dummy = _dummy_plan_path(output_root)
    try:
        source_commit, website_commit, plans, documents = pages_output.build_plan(
            site_root,
            source_root,
            dummy,
        )
    except (OSError, pages_output.OutputError, UnicodeError, ValueError):
        raise VerificationError("baseline_plan_invalid") from None
    if COMMIT_RE.fullmatch(source_commit) is None or COMMIT_RE.fullmatch(website_commit) is None:
        raise VerificationError("baseline_commit_invalid")

    files, directories = _scan_tree(output_root)
    by_path, total_bytes = _verify_inventory(output_root, plans, files, directories)
    _verify_preview_inventory(set(by_path))
    for relative, plan in by_path.items():
        size, digest = _hash_regular(
            output_root.joinpath(*PurePosixPath(relative).parts),
            max(plan.size, pages_output.MAX_FILE_BYTES),
        )
        if size != plan.size or digest != plan.sha256:
            raise VerificationError("output_hash_mismatch")

    locale_paths = _locale_paths(files, "assets/locales")
    if set(locale_paths) != EXPECTED_LOCALES:
        raise VerificationError("locale_inventory_incomplete")
    _validate_locale_files(output_root, files, "assets/locales", require_status=True)
    _validate_locale_files(output_root, files, "assets/policies", require_status=False)
    _validate_film_strings(output_root, files)
    _validate_captions(output_root, set(files), set(locale_paths))
    _validate_generated_outputs(output_root, set(files), source_root, source_commit)

    final_files, final_directories = _scan_tree(output_root)
    if set(final_files) != set(files) or set(final_directories) != set(directories):
        raise VerificationError("output_changed_during_check")
    if any(_stat_fingerprint(final_files[name]) != _stat_fingerprint(files[name]) for name in files):
        raise VerificationError("output_changed_during_check")
    return VerificationReport(
        source_commit=source_commit,
        website_commit=website_commit,
        file_count=len(files),
        total_bytes=total_bytes,
        document_count=len(documents),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a complete ShadowPlayer Pages output directory.")
    parser.add_argument("--out", required=True, help="Existing Pages output directory")
    parser.add_argument("--source", required=True, help="Clean Source_Code Git checkout")
    parser.add_argument("--site", required=True, help="Clean Website Git checkout")
    args = parser.parse_args(argv)
    try:
        report = verify_output(Path(args.out), Path(args.source), Path(args.site))
    except VerificationError as exc:
        print("verify_output: error: " + exc.code, file=sys.stderr)
        return 2
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print("verify_output: error: verification_failed", file=sys.stderr)
        return 2
    print(
        "verify_output: verified "
        + str(report.file_count)
        + " files; source="
        + report.source_commit
        + "; website="
        + report.website_commit
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
