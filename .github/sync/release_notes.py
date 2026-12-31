#!/usr/bin/env python3
"""Generate bounded release notes from validated, local release metadata."""

# Modified by: OpenAI-Codex_GitHubREPOManager01

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote

import release_data


AUTHOR = "OpenAI-Codex_release_notes45"
RELEASES_URL = "https://github.com/KingsleyHK0323/ShadowPlayer/releases"
CHANNELS = frozenset(("snapshot", "release", "legacy", "unknown"))
ASSET_KINDS = frozenset(("setup", "msi", "checksums"))
RELEASE_FIELDS = frozenset(
    ("available", "tag", "version", "channel", "url", "publishedAt", "assets", "verified")
)
LATEST_FIELDS = RELEASE_FIELDS | frozenset(("schemaVersion", "modifiedBy"))
CATEGORY_LABELS = {
    "feat": "Features", "fix": "Fixes", "perf": "Performance",
    "refactor": "Refactoring", "docs": "Documentation", "test": "Tests",
    "build": "Build", "ci": "CI", "style": "Style", "chore": "Maintenance",
    "revert": "Reverts",
}
CONVENTIONAL_COMMIT = re.compile(
    r"^(feat|fix|perf|refactor|docs|test|build|ci|style|chore|revert)"
    r"(?:\([A-Za-z0-9._/-]{1,64}\))?!?:\s+\S"
)
TAG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
VERSION_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
MODIFIED_BY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
ASSET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,159}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
GIT_OBJECT_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
PUBLISHED_AT_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
START_MARKER = b"<!-- RELEASE-START -->"
END_MARKER = b"<!-- RELEASE-END -->"


class ReleaseNotesError(ValueError):
    """Raised when release metadata or document boundaries are unsafe."""


def _fail_constant(value: str) -> None:
    raise ReleaseNotesError("JSON contains a non-standard numeric value.")


def _unique_object(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ReleaseNotesError("JSON contains a duplicate object key.")
        result[key] = value
    return result


def load_json(path: Path) -> Any:
    if path.is_symlink() or not path.is_file():
        raise ReleaseNotesError("Required JSON input is missing or is not a regular file.")
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_fail_constant,
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ReleaseNotesError("Could not read valid UTF-8 JSON input.") from exc


def _expect_keys(value: Any, expected: frozenset, label: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ReleaseNotesError(label + " must be a JSON object.")
    actual = frozenset(value)
    if actual != expected:
        missing, extra = expected - actual, actual - expected
        details = []
        if missing:
            details.append("missing fields")
        if extra:
            details.append("unexpected fields")
        raise ReleaseNotesError(label + " has " + " and ".join(details) + ".")
    return value


def _safe_string(value: Any, label: str, pattern: Optional[re.Pattern] = None) -> str:
    if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
        raise ReleaseNotesError(label + " must be a non-empty printable string.")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ReleaseNotesError(label + " has an unsupported format.")
    return value


def _parse_published_at(value: Any, label: str) -> Optional[datetime]:
    if value is None:
        return None
    if not isinstance(value, str) or PUBLISHED_AT_PATTERN.fullmatch(value) is None:
        raise ReleaseNotesError(label + " must be an ISO 8601 timestamp or null.")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ReleaseNotesError(label + " is not a valid timestamp.") from exc
    if parsed.tzinfo is None:
        raise ReleaseNotesError(label + " must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _asset_url(tag: str, name: str) -> str:
    return (
        RELEASES_URL + "/download/" + quote(tag, safe="-._~")
        + "/" + quote(name, safe="-._~")
    )


def _validate_asset(value: Any, tag: str, index: int) -> Dict[str, Any]:
    label = "assets[" + str(index) + "]"
    asset = _expect_keys(value, frozenset(("name", "url", "sha256", "size", "kind")), label)
    name = _safe_string(asset["name"], label + ".name", ASSET_NAME_PATTERN)
    if name.endswith((" ", ".")):
        raise ReleaseNotesError(label + ".name has an unsafe trailing character.")
    kind = _safe_string(asset["kind"], label + ".kind")
    if kind not in ASSET_KINDS:
        raise ReleaseNotesError(label + ".kind is unsupported.")
    if asset["url"] != _asset_url(tag, name):
        raise ReleaseNotesError(label + ".url is not the expected official GitHub asset URL.")
    digest = asset["sha256"]
    if digest is not None and (
        not isinstance(digest, str) or SHA256_PATTERN.fullmatch(digest) is None
    ):
        raise ReleaseNotesError(label + ".sha256 must be lowercase SHA-256 or null.")
    size = asset["size"]
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ReleaseNotesError(label + ".size must be a positive integer.")
    return {"name": name, "url": asset["url"], "sha256": digest, "size": size, "kind": kind}


def validate_release(value: Any, label: str, *, require_available: bool) -> Dict[str, Any]:
    release = _expect_keys(value, RELEASE_FIELDS, label)
    available = release["available"]
    if not isinstance(available, bool):
        raise ReleaseNotesError(label + ".available must be a boolean.")
    if require_available and not available:
        raise ReleaseNotesError(label + " must describe an available release.")
    tag, version, channel = release["tag"], release["version"], release["channel"]
    if available:
        tag = _safe_string(tag, label + ".tag", TAG_PATTERN)
    elif tag is not None:
        raise ReleaseNotesError(label + ".tag must be null when unavailable.")
    if version is not None and (
        not isinstance(version, str) or VERSION_PATTERN.fullmatch(version) is None
    ):
        raise ReleaseNotesError(label + ".version must be numeric x.y.z or null.")
    if not available and version is not None:
        raise ReleaseNotesError(label + ".version must be null when unavailable.")
    if version is not None and tag is None:
        raise ReleaseNotesError(label + ".tag is required when a version is present.")
    if not isinstance(channel, str) or channel not in CHANNELS:
        raise ReleaseNotesError(label + ".channel is unsupported.")
    if not available and channel != "unknown":
        raise ReleaseNotesError(label + ".channel must be unknown when unavailable.")
    expected_url = RELEASES_URL
    if available and version is not None:
        expected_url += "/tag/" + quote(tag, safe="-._~")
    if release["url"] != expected_url:
        raise ReleaseNotesError(label + ".url is not the expected official release URL.")
    published_at = _parse_published_at(release["publishedAt"], label + ".publishedAt")
    if not available and published_at is not None:
        raise ReleaseNotesError(label + ".publishedAt must be null when unavailable.")

    if not isinstance(release["assets"], list):
        raise ReleaseNotesError(label + ".assets must be an array.")
    assets, kinds, names = [], set(), set()
    for index, item in enumerate(release["assets"]):
        if not available:
            raise ReleaseNotesError(label + ".assets must be empty when unavailable.")
        asset = _validate_asset(item, tag, index)
        if asset["kind"] in kinds or asset["name"] in names:
            raise ReleaseNotesError(label + ".assets contains a duplicate kind or name.")
        kinds.add(asset["kind"])
        names.add(asset["name"])
        assets.append(asset)

    if ("setup" in kinds) != ("msi" in kinds):
        raise ReleaseNotesError(label + ".assets must not contain a partial installer pair.")

    verified = release["verified"]
    if not isinstance(verified, bool):
        raise ReleaseNotesError(label + ".verified must be a boolean.")
    if not available and verified:
        raise ReleaseNotesError(label + ".verified must be false when unavailable.")
    if verified and (
        kinds != ASSET_KINDS or any(asset["sha256"] is None for asset in assets)
    ):
        raise ReleaseNotesError(label + ".verified requires setup, msi, and checksums SHA-256 values.")
    return {
        "available": available, "tag": tag, "version": version, "channel": channel,
        "url": release["url"], "publishedAt": release["publishedAt"],
        "assets": assets, "verified": verified,
    }


def load_release_inputs(out_dir: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    data_dir = out_dir / "data"
    if data_dir.is_symlink() or not data_dir.is_dir():
        raise ReleaseNotesError("Generated data directory is missing or unsafe.")
    latest_root = _expect_keys(
        load_json(data_dir / "latest-release.json"), LATEST_FIELDS, "latest-release.json"
    )
    if (
        isinstance(latest_root["schemaVersion"], bool)
        or not isinstance(latest_root["schemaVersion"], int)
        or latest_root["schemaVersion"] != 1
    ):
        raise ReleaseNotesError("latest-release.json has an unsupported schemaVersion.")
    _safe_string(latest_root["modifiedBy"], "latest-release.json.modifiedBy", MODIFIED_BY_PATTERN)
    latest = validate_release(
        {key: latest_root[key] for key in RELEASE_FIELDS},
        "latest-release.json",
        require_available=False,
    )

    releases_root = _expect_keys(
        load_json(data_dir / "releases.json"),
        frozenset(("schemaVersion", "modifiedBy", "releases")),
        "releases.json",
    )
    if (
        isinstance(releases_root["schemaVersion"], bool)
        or not isinstance(releases_root["schemaVersion"], int)
        or releases_root["schemaVersion"] != 1
    ):
        raise ReleaseNotesError("releases.json has an unsupported schemaVersion.")
    _safe_string(releases_root["modifiedBy"], "releases.json.modifiedBy", MODIFIED_BY_PATTERN)
    if not isinstance(releases_root["releases"], list):
        raise ReleaseNotesError("releases.json.releases must be an array.")
    by_tag: Dict[str, Dict[str, Any]] = {}
    for index, item in enumerate(releases_root["releases"]):
        record = validate_release(
            item, "releases.json.releases[" + str(index) + "]", require_available=True
        )
        if record["tag"] in by_tag:
            raise ReleaseNotesError("releases.json contains a duplicate tag.")
        by_tag[record["tag"]] = record
    if latest["available"]:
        prior = by_tag.get(latest["tag"])
        if prior is not None and prior != latest:
            raise ReleaseNotesError("The latest release conflicts with the release history entry.")
        by_tag[latest["tag"]] = latest
    ordered = sorted(
        by_tag.values(),
        key=lambda item: (
            _parse_published_at(item["publishedAt"], "publishedAt")
            or datetime.min.replace(tzinfo=timezone.utc),
            item["tag"],
        ),
    )
    return latest, ordered


class GitRepository:
    """Read commits from validated release tag ranges without a shell."""

    def __init__(self, source: Path, runner: Optional[Callable[..., Any]] = None) -> None:
        self.source = source
        self.runner = runner or subprocess.run

    def _run(self, arguments: Sequence[str]) -> Optional[bytes]:
        try:
            result = self.runner(
                ["git", "--no-pager", *arguments],
                cwd=str(self.source),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                shell=False,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        output = result.stdout
        if isinstance(output, str):
            return output.encode("utf-8", errors="replace")
        return output if isinstance(output, bytes) else None

    def _resolve_tag(self, tag: str) -> Optional[str]:
        output = self._run(["rev-parse", "--verify", "--quiet", "refs/tags/" + tag + "^{commit}"])
        if output is None:
            return None
        value = output.decode("ascii", errors="ignore").strip()
        return value if GIT_OBJECT_PATTERN.fullmatch(value) is not None else None

    def commits_between(self, previous_tag: str, current_tag: str) -> Optional[List[Tuple[str, str]]]:
        previous, current = self._resolve_tag(previous_tag), self._resolve_tag(current_tag)
        if previous is None or current is None:
            return None
        output = self._run(
            [
                "log", "--format=%H%x00%s", previous + ".." + current,
                "--no-ext-diff", "--no-textconv",
            ]
        )
        if output is None:
            return None
        rows = []
        for line in output.decode("utf-8", errors="replace").splitlines():
            if "\x00" in line:
                sha, subject = line.split("\x00", 1)
                if GIT_OBJECT_PATTERN.fullmatch(sha) is not None:
                    rows.append((sha, subject))
        return rows


def _summary(commits: Sequence[Dict[str, str]], fallback: str) -> str:
    if not commits:
        return fallback
    counts: Dict[str, int] = {}
    for commit in commits:
        counts[commit["category"]] = counts.get(commit["category"], 0) + 1
    parts = []
    for category, label in CATEGORY_LABELS.items():
        count = counts.get(category, 0)
        if count:
            noun = "conventional commit" if count == 1 else "conventional commits"
            parts.append(label + ": " + str(count) + " " + noun)
    return "; ".join(parts) + "."


def build_change_records(
    releases: Sequence[Dict[str, Any]], git_repository: GitRepository
) -> List[Dict[str, Any]]:
    chronological = sorted(
        releases,
        key=lambda item: (
            _parse_published_at(item["publishedAt"], "publishedAt")
            or datetime.min.replace(tzinfo=timezone.utc),
            item["tag"],
        ),
    )
    records, previous = [], None
    for release in chronological:
        commits: List[Dict[str, str]] = []
        if previous is None:
            summary = "No earlier published release tag is available for comparison."
        else:
            rows = git_repository.commits_between(previous["tag"], release["tag"])
            if rows is None:
                summary = "Release comparison is unavailable because a required Git tag could not be read."
            else:
                seen = set()
                for sha, subject in rows:
                    match = CONVENTIONAL_COMMIT.match(subject)
                    if match is None or sha in seen:
                        continue
                    seen.add(sha)
                    commits.append({"sha": sha, "category": match.group(1)})
                summary = _summary(
                    commits, "No conventional commits were found between the known release tags."
                )
        records.append({
            "tag": release["tag"], "url": release["url"],
            "publishedAt": release["publishedAt"], "summary": summary, "commits": commits,
        })
        previous = release
    records.reverse()
    return records


def _snapshot_display_title(release: Dict[str, Any]) -> Optional[str]:
    version = release["version"]
    if (
        release["channel"] != "snapshot"
        or release["verified"] is not True
        or not isinstance(version, str)
        or re.fullmatch(r"(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,3})", version) is None
        or release["tag"] != "Snapshot-v" + version
    ):
        return None
    if release["tag"] == release_data.SNAPSHOT_111_TAG:
        return release_data.SNAPSHOT_111_DISPLAY_TITLE
    if release["tag"] == "Snapshot-v1.1.0":
        return "Snapshot Version 1.1.0"
    return "Snapshot v" + version


def render_readme_section(latest: Dict[str, Any]) -> str:
    lines = ["### Latest release"]
    if not latest["available"]:
        lines.extend((
            "", "No release is currently listed by the supplied release metadata.",
            "", "Release metadata does not establish product acceptance readiness.",
        ))
        return "\n".join(lines)
    display = _snapshot_display_title(latest) or latest["version"] or latest["tag"]
    lines.extend(("", "- Release: [" + display + "](" + latest["url"] + ")"))
    if latest["version"] is not None:
        lines.append("- Version: " + latest["version"])
    lines.append("- Tag: " + latest["tag"])
    lines.append("- Channel: " + latest["channel"].title())
    assets = latest["assets"]
    if not any(asset["kind"] in ("setup", "msi") for asset in assets):
        lines.append("- Installer assets: none are listed.")
    labels = {"setup": "Setup EXE", "msi": "MSI", "checksums": "Checksum list"}
    for asset in assets:
        digest = asset["sha256"] if asset["sha256"] is not None else "not provided"
        lines.append(
            "- " + labels[asset["kind"]] + ": [" + asset["name"] + "](" + asset["url"]
            + ") — SHA-256: " + digest
        )
    if latest["verified"] and latest["tag"] == release_data.SNAPSHOT_111_TAG and latest["version"] == "1.1.1" and latest["channel"] == "snapshot":
        pin = release_data.SNAPSHOT_111_RELEASE
        for asset in pin["linuxAssets"]:
            lines.append("- Linux: [" + asset["name"] + "](" + asset["url"] + ") - SHA-256: " + asset["sha256"])
        lines.append("- Windows source: [" + pin["windowsSource"] + "](https://github.com/KingsleyHK0323/ShadowPlayer/commit/" + pin["windowsSource"] + ")")
        lines.append("- Linux source: [" + pin["linuxSource"] + "](https://github.com/KingsleyHK0323/ShadowPlayer/commit/" + pin["linuxSource"] + ")")
    if latest["verified"]:
        lines.append("- Installer and checksum asset hashes are marked verified by the supplied metadata.")
    else:
        lines.append("- Asset verification is not marked complete.")
    if latest["channel"] == "snapshot":
        lines.append("- Snapshot builds are not formal acceptance releases.")
    lines.append("- This release listing does not mark product acceptance as complete.")
    return "\n".join(lines)


def render_changelog_section(
    records: Sequence[Dict[str, Any]], by_tag: Dict[str, Dict[str, Any]]
) -> str:
    lines = ["## Release notes"]
    if not records:
        return "\n".join(lines + ["", "No published releases are listed by the supplied release metadata."])
    for change in records:
        release = by_tag[change["tag"]]
        title = change["tag"]
        if release["version"] is not None and release["tag"].startswith("v"):
            title = release["tag"]
        elif release["version"] is not None:
            title = "v" + release["version"]
        title = _snapshot_display_title(release) or title
        date = _parse_published_at(change["publishedAt"], "publishedAt")
        suffix = " — " + date.date().isoformat() if date is not None else ""
        lines.extend(("", "### [" + title + "](" + change["url"] + ")" + suffix))
        lines.append("- Channel: " + release["channel"].title())
        lines.append("- " + change["summary"])
        if release["channel"] == "snapshot":
            lines.append("- Snapshot builds are not formal acceptance releases.")
    return "\n".join(lines)


def _line_content(line: bytes) -> bytes:
    if line.endswith(b"\r\n"):
        return line[:-2]
    if line.endswith(b"\n") or line.endswith(b"\r"):
        return line[:-1]
    return line


def replace_generated_region(document: bytes, body: str, label: str) -> bytes:
    if document.count(START_MARKER) != 1 or document.count(END_MARKER) != 1:
        raise ReleaseNotesError(label + " must contain exactly one pair of release markers.")
    lines = document.splitlines(keepends=True)
    starts, ends, offset = [], [], 0
    for index, line in enumerate(lines):
        content = _line_content(line)
        if content == START_MARKER:
            starts.append((index, offset, line))
        if content == END_MARKER:
            ends.append((index, offset, line))
        offset += len(line)
    if len(starts) != 1 or len(ends) != 1:
        raise ReleaseNotesError(label + " release markers must each occupy one complete line.")
    start_index, start_offset, start_line = starts[0]
    end_index, end_offset, _ = ends[0]
    if start_index >= end_index:
        raise ReleaseNotesError(label + " release markers are out of order.")
    if start_line.endswith(b"\r\n"):
        newline = b"\r\n"
    elif start_line.endswith(b"\n"):
        newline = b"\n"
    elif start_line.endswith(b"\r"):
        newline = b"\r"
    else:
        raise ReleaseNotesError(label + " start marker must end with a line break.")
    body_bytes = (body.rstrip("\r\n") + "\n\n").replace(
        "\n", newline.decode("ascii")
    ).encode("utf-8")
    return document[:start_offset + len(start_line)] + body_bytes + document[end_offset:]


def prepare_document_updates(source: Path, readme_body: str, changelog_body: str) -> Dict[str, bytes]:
    updates = {}
    for name, body in (("README.md", readme_body), ("Change Log.md", changelog_body)):
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ReleaseNotesError(name + " is missing or is not a regular file.")
        try:
            original = path.read_bytes()
            original.decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ReleaseNotesError(name + " is not readable as UTF-8.") from exc
        updates[name] = replace_generated_region(original, body, name)
    return updates


def make_changes_payload(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    return {"schemaVersion": 1, "modifiedBy": AUTHOR, "releases": list(records)}


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def render_draft(latest: Dict[str, Any], records: Sequence[Dict[str, Any]]) -> str:
    if not latest["available"]:
        return "# Release notes\n\nNo current release is listed by the supplied metadata.\n"
    change = next((row for row in records if row["tag"] == latest["tag"]), None)
    summary = change["summary"] if change is not None else "Release history is unavailable for this tag."
    lines = ["# Release notes for " + latest["tag"], "", summary]
    if latest["channel"] == "snapshot":
        lines.extend(("", "Snapshot build; this is not a formal acceptance release."))
    return "\n".join(lines) + "\n"


def _resolved_directory(value: str, label: str) -> Path:
    path = Path(value).expanduser()
    if path.exists() and path.is_symlink():
        raise ReleaseNotesError(label + " must not be a symbolic link.")
    resolved = path.resolve()
    if resolved.exists() and not resolved.is_dir():
        raise ReleaseNotesError(label + " must be a directory.")
    return resolved


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ReleaseNotesError("Refusing to write through an unsafe output path.")
    path.write_bytes(data)


def _load_paths(source_value: str, out_value: str) -> Tuple[Path, Path]:
    source = _resolved_directory(source_value, "--source")
    if not source.is_dir() or not ((source / ".git").is_dir() or (source / ".git").is_file()):
        raise ReleaseNotesError("--source must be a Git checkout.")
    out_dir = _resolved_directory(out_value, "--out")
    if _is_within(out_dir, source):
        raise ReleaseNotesError("--out must be outside the source checkout.")
    return source, out_dir


def _draft_path(value: str, source: Path, out_dir: Path) -> Path:
    draft = Path(value).expanduser().resolve()
    if _is_within(draft, source):
        raise ReleaseNotesError("--draft must be outside the source checkout.")
    if draft == (out_dir / "data" / "changes.json").resolve():
        raise ReleaseNotesError("--draft must not overwrite data/changes.json.")
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    if os.environ.get("GITHUB_ACTIONS") != "true" or not runner_temp_value:
        raise ReleaseNotesError("--draft is restricted to a private GitHub Actions runner.")
    runner_temp = Path(runner_temp_value).expanduser().resolve()
    if draft == runner_temp or not _is_within(draft, runner_temp):
        raise ReleaseNotesError("--draft must be inside RUNNER_TEMP.")
    return draft


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate release notes from local release metadata.")
    parser.add_argument("--source", required=True, help="Path to the source Git checkout.")
    parser.add_argument("--out", required=True, help="Path to the generated data directory.")
    parser.add_argument("--write", action="store_true", help="Update only the marked README and Change Log sections.")
    parser.add_argument("--draft", help="Optional private release-draft output path.")
    args = parser.parse_args(argv)
    try:
        source, out_dir = _load_paths(args.source, args.out)
        latest, releases = load_release_inputs(out_dir)
        records = build_change_records(releases, GitRepository(source))
        by_tag = {release["tag"]: release for release in releases}
        readme_body = render_readme_section(latest)
        changelog_body = render_changelog_section(records, by_tag)
        updates, document_error = None, None
        if args.write:
            try:
                updates = prepare_document_updates(source, readme_body, changelog_body)
            except ReleaseNotesError as exc:
                document_error = exc
        _write_bytes(
            out_dir / "data" / "changes.json",
            _json_bytes(make_changes_payload(records)),
        )
        if args.draft:
            _write_bytes(
                _draft_path(args.draft, source, out_dir),
                render_draft(latest, records).encode("utf-8"),
            )
        if document_error is not None:
            raise document_error
        if args.write and updates is not None:
            for name, content in updates.items():
                (source / name).write_bytes(content)
        print("Generated data/changes.json.")
        if args.write:
            print("Updated the marked README.md and Change Log.md sections.")
        if args.draft:
            print("Wrote the requested private release draft.")
        return 0
    except (OSError, ReleaseNotesError) as exc:
        print("release_notes: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
# OpenAI-Codex_SourceCode03
