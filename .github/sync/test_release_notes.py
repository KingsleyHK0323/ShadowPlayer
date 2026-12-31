"""Offline static-contract tests for release-note generation.

Author: OpenAI-Codex_release_notes45
Modified by: OpenAI-Codex_GitHubREPOManager01
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release_notes import (
    AUTHOR,
    RELEASES_URL,
    _draft_path,
    ReleaseNotesError,
    build_change_records,
    load_json,
    load_release_inputs,
    make_changes_payload,
    prepare_document_updates,
    render_changelog_section,
    render_readme_section,
    replace_generated_region,
    validate_release,
)


def asset(tag, name, kind, digest="a" * 64):
    return {
        "name": name,
        "url": RELEASES_URL + "/download/" + tag + "/" + name,
        "sha256": digest,
        "size": 1234,
        "kind": kind,
    }


def release(tag="v1.0.0", channel="release", verified=True):
    return {
        "available": True,
        "tag": tag,
        "version": "1.0.0",
        "channel": channel,
        "url": RELEASES_URL + "/tag/" + tag,
        "publishedAt": "2026-12-21T12:30:00Z",
        "assets": [
            asset(tag, "ShadowPlayer_1.0.0_x64-setup.exe", "setup"),
            asset(tag, "ShadowPlayer_1.0.0_x64_en-US.msi", "msi"),
            asset(tag, "SHA256SUMS.txt", "checksums"),
        ],
        "verified": verified,
    }


def latest_root(record=None, modified_by="OpenAI-Codex_release_manager"):
    data = release() if record is None else record
    return {"schemaVersion": 1, "modifiedBy": modified_by, **data}


def write_inputs(root, latest, releases):
    data = root / "data"
    data.mkdir(parents=True)
    (data / "latest-release.json").write_text(json.dumps(latest), encoding="utf-8")
    (data / "releases.json").write_text(
        json.dumps({"schemaVersion": 1, "modifiedBy": "OpenAI-Codex_release_manager", "releases": releases}),
        encoding="utf-8",
    )


class FakeGit:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def commits_between(self, previous_tag, current_tag):
        self.calls.append((previous_tag, current_tag))
        return self.rows


class ReleaseDataTests(unittest.TestCase):
    def test_loads_latest_and_deduplicates_matching_latest_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            record = release()
            write_inputs(root, latest_root(record), [record])
            latest, releases = load_release_inputs(root)
        self.assertEqual(latest["tag"], "v1.0.0")
        self.assertEqual([item["tag"] for item in releases], ["v1.0.0"])

    def test_rejects_non_integer_schema_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            latest = latest_root()
            latest["schemaVersion"] = 1.0
            write_inputs(root, latest, [])
            with self.assertRaises(ReleaseNotesError):
                load_release_inputs(root)

    def test_rejects_duplicate_json_object_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "duplicate.json"
            path.write_text('{"schemaVersion":1,"schemaVersion":2}', encoding="utf-8")
            with self.assertRaises(ReleaseNotesError):
                load_json(path)

    def test_rejects_conflicting_duplicate_release_tags(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = release()
            second = dict(first, verified=False)
            write_inputs(root, latest_root(first), [first, second])
            with self.assertRaises(ReleaseNotesError):
                load_release_inputs(root)

    def test_rejects_invalid_version_format(self):
        bad = release()
        bad["version"] = "v1.0.0"
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_draft_is_restricted_to_private_runner_temp(self):
        with tempfile.TemporaryDirectory() as temporary:
            runner_temp = Path(temporary) / "runner"
            runner_temp.mkdir()
            path = runner_temp / "release-draft.md"
            with patch.dict("os.environ", {"GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(runner_temp)}, clear=True):
                self.assertEqual(_draft_path(str(path), Path(temporary) / "source", Path(temporary) / "out"), path)
            with patch.dict("os.environ", {"GITHUB_ACTIONS": "false", "RUNNER_TEMP": str(runner_temp)}, clear=True):
                with self.assertRaises(ReleaseNotesError):
                    _draft_path(str(path), Path(temporary) / "source", Path(temporary) / "out")

    def test_missing_version_uses_base_release_page(self):
        no_version = release(tag="preview")
        no_version["version"] = None
        no_version["url"] = RELEASES_URL
        result = validate_release(no_version, "release", require_available=True)
        self.assertIsNone(result["version"])
        self.assertEqual(result["url"], RELEASES_URL)

    def test_rejects_forged_release_url(self):
        bad = release()
        bad["url"] = "https://example.com/releases/tag/v1.0.0"
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_rejects_forged_asset_url(self):
        bad = release()
        bad["assets"][0]["url"] = "https://github.com.attacker.invalid/KingsleyHK0323/ShadowPlayer"
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_rejects_markdown_in_asset_name(self):
        bad = release()
        bad["assets"][0]["name"] = "[installer](https://attacker.invalid)"
        bad["assets"][0]["url"] = RELEASES_URL + "/download/" + bad["tag"] + "/" + bad["assets"][0]["name"]
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_rejects_duplicate_asset_kind(self):
        bad = release()
        bad["assets"][1]["kind"] = "setup"
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_verified_requires_both_installers_and_checksum_asset(self):
        bad = release()
        bad["assets"] = bad["assets"][:2]
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_unverified_partial_installer_pair_is_rejected(self):
        for missing in (0, 1):
            with self.subTest(missing=missing):
                record = release(verified=False)
                record["assets"].pop(missing)
                with self.assertRaises(ReleaseNotesError):
                    validate_release(record, "release", require_available=True)
        record = release(verified=False)
        record["assets"] = [record["assets"][2]]
        self.assertFalse(validate_release(record, "release", require_available=True)["verified"])

    def test_rejects_uppercase_sha256(self):
        bad = release()
        bad["assets"][0]["sha256"] = "A" * 64
        with self.assertRaises(ReleaseNotesError):
            validate_release(bad, "release", require_available=True)

    def test_unavailable_release_has_null_identity_and_base_url(self):
        unavailable = {
            "available": False,
            "tag": None,
            "version": None,
            "channel": "unknown",
            "url": RELEASES_URL,
            "publishedAt": None,
            "assets": [],
            "verified": False,
        }
        result = validate_release(unavailable, "latest", require_available=False)
        self.assertFalse(result["available"])
        self.assertIsNone(result["tag"])

    def test_snapshot_rendering_is_not_acceptance_claim(self):
        snapshot = release(tag="Snapshot-v1.0.0", channel="snapshot")
        snapshot["url"] = RELEASES_URL + "/tag/" + snapshot["tag"]
        rendered = render_readme_section(snapshot)
        self.assertIn("Snapshot builds are not formal acceptance releases.", rendered)
        self.assertIn("does not mark product acceptance as complete", rendered)

    def test_verified_snapshot_titles_match_in_readme_and_changelog(self):
        for version, title in (
            ("1.0.1", "Snapshot v1.0.1"),
            ("1.1.0", "Snapshot Version 1.1.0"),
            ("1.1.1", "Snapshot Version 1.1.1"),
            ("2.3.4", "Snapshot v2.3.4"),
        ):
            with self.subTest(version=version):
                snapshot = release(tag="Snapshot-v" + version, channel="snapshot")
                snapshot["version"] = version
                records = build_change_records([snapshot], FakeGit([]))
                readme = render_readme_section(snapshot)
                changelog = render_changelog_section(records, {snapshot["tag"]: snapshot})
                link = f"[{title}]({snapshot['url']})"
                self.assertIn(f"- Release: {link}", readme.splitlines())
                self.assertIn(f"### {link} — 2026-12-21", changelog.splitlines())
                for document in (readme, changelog):
                    self.assertIn("Snapshot builds are not formal acceptance releases.", document)

    def test_snapshot_title_requires_verified_matching_canonical_metadata(self):
        for tag, version, verified in (
            ("Snapshot-v1.1.0", "1.1.0", False),
            ("Snapshot-v1.0.3", "1.1.0", True),
            ("snapshot-v1.1.0", "1.1.0", True),
            ("Snapshot-v01.1.0", "01.1.0", True),
            ("Snapshot-v1000.0.2", "1000.0.2", True),
        ):
            with self.subTest(tag=tag, version=version, verified=verified):
                snapshot = release(tag=tag, channel="snapshot", verified=verified)
                snapshot["version"] = version
                records = build_change_records([snapshot], FakeGit([]))
                readme = render_readme_section(snapshot)
                changelog = render_changelog_section(records, {tag: snapshot})
                self.assertIn(f"- Release: [{version}]({snapshot['url']})", readme.splitlines())
                self.assertIn(f"### [v{version}]({snapshot['url']}) — 2026-12-21", changelog.splitlines())
                self.assertNotIn("[Snapshot ", readme)
                self.assertNotIn("[Snapshot ", changelog)

    def test_other_channels_and_unavailable_notes_keep_existing_titles(self):
        for tag, version, channel, readme_title, changelog_title in (
            ("v1.0.0", "1.0.0", "release", "1.0.0", "v1.0.0"),
            ("latest", "0.0.1", "legacy", "0.0.1", "v0.0.1"),
            ("preview", None, "unknown", "preview", "preview"),
            ("Snapshot-v1.1.0", "1.1.0", "release", "1.1.0", "v1.1.0"),
        ):
            with self.subTest(tag=tag, channel=channel):
                record = release(tag=tag, channel=channel)
                record["version"] = version
                if version is None:
                    record["url"] = RELEASES_URL
                records = build_change_records([record], FakeGit([]))
                readme = render_readme_section(record)
                changelog = render_changelog_section(records, {tag: record})
                self.assertIn(f"- Release: [{readme_title}]({record['url']})", readme.splitlines())
                self.assertIn(f"### [{changelog_title}]({record['url']}) — 2026-12-21", changelog.splitlines())

        self.assertIn("No release is currently listed", render_readme_section({"available": False}))
        self.assertIn("No published releases are listed", render_changelog_section([], {}))

    def test_changes_payload_has_frozen_top_level_contract(self):
        payload = make_changes_payload([])
        self.assertEqual(set(payload), {"schemaVersion", "modifiedBy", "releases"})
        self.assertEqual(payload["schemaVersion"], 1)
        self.assertEqual(payload["modifiedBy"], AUTHOR)
        self.assertEqual(payload["releases"], [])


class ReleaseSummaryTests(unittest.TestCase):
    def test_groups_conventional_commit_types_and_deduplicates_shas(self):
        older = release(tag="v1.0.0")
        newer = release(tag="v1.1.0")
        newer["version"] = "1.1.0"
        newer["url"] = RELEASES_URL + "/tag/v1.1.0"
        git = FakeGit([
            ("1" * 40, "feat(ui): add release panel"),
            ("2" * 40, "fix: correct checksum display"),
            ("1" * 40, "feat(ui): repeated sha"),
            ("3" * 40, "Merge pull request #42"),
        ])
        records = build_change_records([older, newer], git)
        latest = next(item for item in records if item["tag"] == "v1.1.0")
        self.assertEqual(latest["commits"], [
            {"sha": "1" * 40, "category": "feat"},
            {"sha": "2" * 40, "category": "fix"},
        ])
        self.assertIn("Features: 1 conventional commit", latest["summary"])
        self.assertIn("Fixes: 1 conventional commit", latest["summary"])
        self.assertEqual(len({item["sha"] for item in latest["commits"]}), 2)
        self.assertEqual(git.calls, [("v1.0.0", "v1.1.0")])

    def test_no_previous_tag_has_fallback_summary(self):
        rows = build_change_records([release()], FakeGit([]))
        self.assertEqual(rows[0]["commits"], [])
        self.assertIn("No earlier published release tag", rows[0]["summary"])

    def test_missing_tag_has_fallback_summary(self):
        older = release(tag="v1.0.0")
        newer = release(tag="v1.1.0")
        newer["version"] = "1.1.0"
        newer["url"] = RELEASES_URL + "/tag/v1.1.0"

        class MissingGit:
            def commits_between(self, previous_tag, current_tag):
                return None

        rows = build_change_records([older, newer], MissingGit())
        self.assertIn("required Git tag", rows[0]["summary"])
        self.assertEqual(rows[0]["commits"], [])

    def test_no_conventional_commits_has_fallback_summary(self):
        older = release(tag="v1.0.0")
        newer = release(tag="v1.1.0")
        newer["version"] = "1.1.0"
        newer["url"] = RELEASES_URL + "/tag/v1.1.0"
        rows = build_change_records([older, newer], FakeGit([("4" * 40, "Update files")]))
        self.assertIn("No conventional commits", rows[0]["summary"])
        self.assertEqual(rows[0]["commits"], [])

    def test_output_releases_are_newest_first(self):
        old = release(tag="v1.0.0")
        new = release(tag="v1.1.0")
        new["version"] = "1.1.0"
        new["url"] = RELEASES_URL + "/tag/v1.1.0"
        new["publishedAt"] = "2026-12-22T12:30:00Z"
        rows = build_change_records([new, old], FakeGit([]))
        self.assertEqual([row["tag"] for row in rows], ["v1.1.0", "v1.0.0"])


class MarkerTests(unittest.TestCase):
    def test_replaces_only_between_markers_and_preserves_crlf_and_manual_nogo(self):
        original = (
            b"# README\r\n"
            b"Manual No-Go status stays here.\r\n"
            b"<!-- RELEASE-START -->\r\n"
            b"old generated text\r\n"
            b"<!-- RELEASE-END -->\r\n"
            b"Manual footer stays here.\r\n"
        )
        start_end = original.index(b"\r\n", original.index(b"<!-- RELEASE-START -->")) + 2
        end_start = original.index(b"<!-- RELEASE-END -->")
        updated = replace_generated_region(original, "New release text", "README.md")
        self.assertEqual(updated[:start_end], original[:start_end])
        self.assertEqual(updated[-(len(original) - end_start):], original[end_start:])
        self.assertIn(b"Manual No-Go status stays here.\r\n", updated)
        self.assertIn(b"Manual footer stays here.\r\n", updated)
        self.assertIn(b"New release text\r\n\r\n", updated)

    def test_rejects_missing_or_duplicate_markers(self):
        with self.assertRaises(ReleaseNotesError):
            replace_generated_region(b"# README\n", "body", "README.md")
        duplicate = b"<!-- RELEASE-START -->\n<!-- RELEASE-START -->\n<!-- RELEASE-END -->\n"
        with self.assertRaises(ReleaseNotesError):
            replace_generated_region(duplicate, "body", "README.md")

    def test_rejects_inline_and_reversed_markers(self):
        inline = b"intro <!-- RELEASE-START -->\n<!-- RELEASE-END -->\n"
        reversed_markers = b"<!-- RELEASE-END -->\n<!-- RELEASE-START -->\n"
        with self.assertRaises(ReleaseNotesError):
            replace_generated_region(inline, "body", "README.md")
        with self.assertRaises(ReleaseNotesError):
            replace_generated_region(reversed_markers, "body", "README.md")

    def test_prepares_both_documents_before_any_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            (source / "README.md").write_bytes(
                b"top\n<!-- RELEASE-START -->\nold\n<!-- RELEASE-END -->\nbottom\n"
            )
            (source / "Change Log.md").write_bytes(b"No markers\n")
            before = (source / "README.md").read_bytes()
            with self.assertRaises(ReleaseNotesError):
                prepare_document_updates(source, "readme", "changelog")
            self.assertEqual((source / "README.md").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
# OpenAI-Codex_SourceCode03
