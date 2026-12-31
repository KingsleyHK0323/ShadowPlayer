"""Offline boundary and consistency tests for the Pages output verifier."""

# Modified by: OpenAI-Codex_verify_pages45
# OpenAI-Codex_GitHubREPOManager01

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import metrics
import pages_output
import release_data
import release_notes
import sbom
import verify_output


SOURCE_COMMIT = "a" * 40
WEBSITE_COMMIT = "b" * 40
FILM_IDS = ("01-tour", "02-website", "03-trailer", "04-tutorial")


def _write_bytes(root: Path, relative: str, content: bytes) -> Path:
    path = root.joinpath(*Path(relative).parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _write_json(root: Path, relative: str, value: object) -> bytes:
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _write_bytes(root, relative, raw)
    return raw


def _plan(relative: str, raw: bytes) -> pages_output.FilePlan:
    return pages_output.FilePlan(
        destination=relative,
        source=None,
        generated=raw,
        size=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def _release_record(
    *,
    tag: str = "v1.2.3",
    version: str | None = "1.2.3",
    channel: str = "release",
    verified: bool = True,
) -> dict[str, object]:
    if channel == "legacy":
        assets: list[dict[str, object]] = []
    else:
        names = {
            "setup": "ShadowPlayer_1.2.3_x64-setup.exe",
            "msi": "ShadowPlayer_1.2.3_x64_en-US.msi",
            "checksums": "SHA256SUMS.txt",
        }
        assets = [
            {
                "name": name,
                "url": release_data._asset_url(tag, name),
                "sha256": ("a" if kind == "setup" else "b" if kind == "msi" else "c") * 64,
                "size": index + 1,
                "kind": kind,
            }
            for index, (kind, name) in enumerate(names.items())
        ]
    return {
        "available": True,
        "tag": tag,
        "version": version,
        "channel": channel,
        "url": (
            release_data.RELEASES_URL + "/tag/" + tag
            if version is not None
            else release_data.RELEASES_URL
        ),
        "publishedAt": "2026-12-20T12:00:00Z",
        "assets": assets,
        "verified": verified,
    }


def _write_release_outputs(root: Path, latest: dict[str, object] | None = None) -> None:
    if latest is None:
        latest = {
            "available": False,
            "tag": None,
            "version": None,
            "channel": "unknown",
            "url": release_data.RELEASES_URL,
            "publishedAt": None,
            "assets": [],
            "verified": False,
        }
    latest_doc = {
        "schemaVersion": release_data.SCHEMA_VERSION,
        "modifiedBy": release_data.MODIFIED_BY,
        **latest,
    }
    releases = [latest] if latest["available"] else []
    release_list = {
        "schemaVersion": release_data.SCHEMA_VERSION,
        "modifiedBy": release_data.MODIFIED_BY,
        "releases": releases,
    }
    version_doc = dict(latest_doc)
    if latest["tag"] == release_data.SNAPSHOT_111_TAG:
        version_doc["linuxAssets"] = list(release_data.SNAPSHOT_111_RELEASE["linuxAssets"])
    setup = next((asset for asset in latest["assets"] if asset["kind"] == "setup"), None)
    if latest["verified"] and latest["channel"] in {"release", "snapshot"} and setup is not None:
        version_doc["downloadUrl"] = setup["url"]
        version_doc["sha256"] = setup["sha256"]
    else:
        version_doc["downloadUrl"] = None
        version_doc["sha256"] = None
    changes: list[dict[str, object]] = []
    if releases:
        record = releases[0]
        changes.append(
            {
                "tag": record["tag"],
                "url": record["url"],
                "publishedAt": record["publishedAt"],
                "summary": "No earlier published release tag is available for comparison.",
                "commits": [],
            }
        )
    _write_json(root, "data/latest-release.json", latest_doc)
    _write_json(root, "data/releases.json", release_list)
    _write_json(root, "version.json", version_doc)
    _write_json(root, "data/changes.json", release_notes.make_changes_payload(changes))
    _write_bytes(root, "releases.atom", release_data._atom_bytes(releases))


def _make_bom(source_commit: str = SOURCE_COMMIT) -> dict[str, object]:
    return {
        "$schema": "https://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": "urn:uuid:12345678-1234-5678-1234-567812345678",
        "version": 1,
        "metadata": {
            "timestamp": "2026-12-22T03:00:00Z",
            "component": {"version": source_commit},
        },
        "components": [],
        "dependencies": [],
    }


class WebVttTests(unittest.TestCase):
    def test_parses_ordered_webvtt_cues_and_settings(self) -> None:
        raw = (
            b"WEBVTT\n\n"
            b"first\n00:00:01.000 --> 00:00:02.500 line:80%\nFirst line.\n\n"
            b"00:00:03.000 --> 00:00:04.000\nSecond line.\n"
        )
        self.assertEqual(
            verify_output._vtt_timings(raw),
            ((1000, 2500), (3000, 4000)),
        )

    def test_rejects_invalid_or_missing_cue_timing(self) -> None:
        for raw in (
            b"not webvtt\n\n00:00:01.000 --> 00:00:02.000\ntext\n",
            b"WEBVTT\n\ncue\nno timing\n",
            b"WEBVTT\n\n00:00:03.000 --> 00:00:02.000\ntext\n",
        ):
            with self.subTest(raw=raw), self.assertRaises(verify_output.VerificationError):
                verify_output._vtt_timings(raw)

    def test_does_not_mistake_cue_ids_for_special_webvtt_blocks(self) -> None:
        raw = (
            b"WEBVTT\n\nSTYLEGUIDE\n00:00:01.000 --> 00:00:02.000\nCaption.\n"
            b"\nNOTES\n00:00:03.000 --> 00:00:04.000\nAnother caption.\n"
        )
        self.assertEqual(
            verify_output._vtt_timings(raw),
            ((1000, 2000), (3000, 4000)),
        )


class LocaleValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _write_locale_files(self, *, mismatch: str | None = None) -> set[str]:
        files: set[str] = set()
        for locale in verify_output.EXPECTED_LOCALES:
            messages = {"shared.key": "Translated"}
            if locale == mismatch:
                messages["extra.key"] = "Unexpected"
            document: dict[str, object] = {
                "locale": locale,
                "schemaVersion": 1,
                "status": "source-complete" if locale == "en" else "translated",
                "messages": messages,
                "modifiedBy": "OpenAI-Codex_test",
            }
            if locale != "en":
                document["websiteIssuesBy"] = {"placeholder": "extra metadata is allowed"}
            relative = f"assets/locales/{locale}.json"
            _write_json(self.root, relative, document)
            files.add(relative)
        return files

    def test_locale_keys_match_while_english_metadata_is_special(self) -> None:
        files = self._write_locale_files()
        paths = verify_output._locale_paths(files, "assets/locales")
        self.assertEqual(set(paths), set(verify_output.EXPECTED_LOCALES))
        self.assertEqual(
            verify_output._validate_locale_files(
                self.root, files, "assets/locales", require_status=True
            ),
            {"shared.key"},
        )

    def test_rejects_missing_locale_or_changed_shared_keys(self) -> None:
        files = self._write_locale_files(mismatch="fr")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_locale_files(
                self.root, files, "assets/locales", require_status=True
            )
        files.remove("assets/locales/fr.json")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_locale_files(
                self.root, files, "assets/locales", require_status=True
            )

    def test_film_strings_require_all_locales_and_shared_keys(self) -> None:
        messages = {
            locale: {"title01": "A film"}
            for locale in verify_output.EXPECTED_LOCALES
        }
        _write_json(
            self.root,
            "assets/film-strings.json",
            {"version": 1, "modifiedBy": "OpenAI-Codex_test", "messages": messages},
        )
        verify_output._validate_film_strings(self.root, {"assets/film-strings.json"})
        messages["fr"] = {"other": "Different key"}
        _write_json(
            self.root,
            "assets/film-strings.json",
            {"version": 1, "modifiedBy": "OpenAI-Codex_test", "messages": messages},
        )
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_film_strings(self.root, {"assets/film-strings.json"})

    def test_release_strings_are_checked_when_the_website_branch_has_them(self) -> None:
        film_messages = {
            locale: {"sectionHeading": "Releases"}
            for locale in verify_output.EXPECTED_LOCALES
        }
        release_messages = {
            locale: {"sectionHeading": "Releases"}
            for locale in verify_output.EXPECTED_LOCALES
        }
        film = {
            "version": 1,
            "modifiedBy": "OpenAI-Codex_test",
            "messages": film_messages,
        }
        release = dict(film, messages=release_messages)
        _write_json(self.root, "assets/film-strings.json", film)
        _write_json(self.root, "assets/release-strings.json", release)
        files = {"assets/film-strings.json", "assets/release-strings.json"}
        verify_output._validate_film_strings(self.root, files)
        release_messages["ja"] = {"different": "A translated label"}
        _write_json(self.root, "assets/release-strings.json", release)
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_film_strings(self.root, files)


class CaptionValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _complete_caption_set(self, changed_locale: str | None = None) -> set[str]:
        files = {"videos/manifest.json"}
        videos = []
        master = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nEnglish.\n"
        translated = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nTranslated.\n"
        for film_id in FILM_IDS:
            master_path = f"videos/{film_id}/master.vtt"
            _write_bytes(self.root, master_path, master)
            files.add(master_path)
            videos.append({"id": film_id, "vtt": f"{film_id}/master.vtt"})
            for locale in verify_output.EXPECTED_LOCALES - {"en"}:
                relative = f"assets/film-captions/{film_id}/{locale}.vtt"
                content = (
                    b"WEBVTT\n\n00:00:02.000 --> 00:00:03.000\nChanged timing.\n"
                    if locale == changed_locale and film_id == FILM_IDS[0]
                    else translated
                )
                _write_bytes(self.root, relative, content)
                files.add(relative)
        videos.append({"id": "05-hero", "vtt": None})
        _write_json(self.root, "videos/manifest.json", {"version": 1, "videos": videos})
        return files

    def test_requires_complete_caption_inventory_and_matching_english_timeline(self) -> None:
        files = self._complete_caption_set()
        self.assertEqual(
            verify_output._validate_captions(
                self.root, files, set(verify_output.EXPECTED_LOCALES)
            ),
            68,
        )

    def test_rejects_missing_caption_and_timing_drift(self) -> None:
        files = self._complete_caption_set(changed_locale="fr")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_captions(
                self.root, files, set(verify_output.EXPECTED_LOCALES)
            )
        files.remove("assets/film-captions/01-tour/fr.vtt")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_captions(
                self.root, files, set(verify_output.EXPECTED_LOCALES)
            )


class GeneratedMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_release_metadata_accepts_unavailable_latest_with_complete_nulls(self) -> None:
        _write_release_outputs(self.root)
        verify_output._validate_release_outputs(self.root)

    def test_release_version_is_bound_to_verified_setup_and_atom_list(self) -> None:
        latest = _release_record()
        _write_release_outputs(self.root, latest)
        verify_output._validate_release_outputs(self.root)

        version_path = self.root / "version.json"
        version = json.loads(version_path.read_text(encoding="utf-8"))
        version["downloadUrl"] = "https://example.invalid/download.exe"
        version_path.write_text(json.dumps(version), encoding="utf-8")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_release_outputs(self.root)

    def test_verified_snapshot_keeps_explicit_download_fields(self) -> None:
        snapshot = _release_record(
            tag="Snapshot-v1.2.3",
            channel="snapshot",
        )
        _write_release_outputs(self.root, snapshot)
        verify_output._validate_release_outputs(self.root)

    def test_version_111_linux_assets_are_strictly_pinned(self) -> None:
        tag = "Snapshot-v1.1.1"
        latest = _release_record(tag=tag, version="1.1.1", channel="snapshot")
        latest["assets"] = [dict(a) for a in release_data.SNAPSHOT_111_RELEASE["windowsAssets"]]
        _write_release_outputs(self.root, latest)
        verify_output._validate_release_outputs(self.root)
        path = self.root / "version.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        missing = dict(original)
        missing.pop("linuxAssets")
        path.write_text(json.dumps(missing), encoding="utf-8")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_release_outputs(self.root)
        path.write_text(json.dumps(original), encoding="utf-8")
        group = [dict(asset) for asset in release_data.SNAPSHOT_111_RELEASE["linuxAssets"]]
        valid = {**original, "linuxAssets": group}
        path.write_text(json.dumps(valid), encoding="utf-8")
        verify_output._validate_release_outputs(self.root)
        for invalid_group in (
            group[:-1], list(reversed(group)), [*group, dict(group[0])],
            [{**group[0], "size": True}, *group[1:]],
            [{**group[0], "size": float(group[0]["size"])}, *group[1:]],
            [{**group[0], "extra": "unexpected"}, *group[1:]],
            [{**group[0], "url": "https://example.invalid/file"}, *group[1:]],
        ):
            with self.subTest(group=invalid_group):
                path.write_text(json.dumps({**original, "linuxAssets": invalid_group}), encoding="utf-8")
                with self.assertRaises(verify_output.VerificationError):
                    verify_output._validate_release_outputs(self.root)
        other = _release_record(tag="Snapshot-v1.2.3", version="1.2.3", channel="snapshot")
        _write_release_outputs(self.root, other)
        other_version = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**other_version, "linuxAssets": group}), encoding="utf-8")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_release_outputs(self.root)

    def test_version_linux_assets_are_optional_and_strictly_pinned(self) -> None:
        tag = "Snapshot-v1.1.0"
        latest = _release_record(tag=tag, version="1.1.0", channel="snapshot")
        for asset, name in zip(latest["assets"], (
            "ShadowPlayer_1.1.0_x64-setup.exe", "ShadowPlayer_1.1.0_x64_en-US.msi", "SHA256SUMS.txt",
        )):
            asset["name"] = name
            asset["url"] = release_data._asset_url(tag, name)
        _write_release_outputs(self.root, latest)
        verify_output._validate_release_outputs(self.root)
        path = self.root / "version.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        group = [dict(asset) for asset in release_data.SNAPSHOT_110_LINUX_RELEASE["linuxAssets"]]
        valid = {**original, "linuxAssets": group}
        path.write_text(json.dumps(valid), encoding="utf-8")
        verify_output._validate_release_outputs(self.root)
        for invalid_group in (
            group[:-1], list(reversed(group)), [*group, dict(group[0])],
            [{**group[0], "size": True}, *group[1:]],
            [{**group[0], "size": float(group[0]["size"])}, *group[1:]],
            [{**group[0], "extra": "unexpected"}, *group[1:]],
            [{**group[0], "url": "https://example.invalid/file"}, *group[1:]],
        ):
            with self.subTest(group=invalid_group):
                path.write_text(json.dumps({**original, "linuxAssets": invalid_group}), encoding="utf-8")
                with self.assertRaises(verify_output.VerificationError):
                    verify_output._validate_release_outputs(self.root)
        other = _release_record(tag="Snapshot-v1.2.3", version="1.2.3", channel="snapshot")
        _write_release_outputs(self.root, other)
        other_version = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**other_version, "linuxAssets": group}), encoding="utf-8")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_release_outputs(self.root)

    def test_release_metadata_rejects_partial_installer_pair(self) -> None:
        latest = _release_record(verified=False)
        latest["assets"].pop(1)
        _write_release_outputs(self.root, latest)
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_release_outputs(self.root)

    def test_legacy_channel_keeps_download_fields_null(self) -> None:
        legacy = _release_record(
            tag="latest",
            version="0.0.1",
            channel="legacy",
            verified=False,
        )
        _write_release_outputs(self.root, legacy)
        verify_output._validate_release_outputs(self.root)

    def test_unavailable_metrics_require_null_payload_fields(self) -> None:
        verify_output._validate_test_metrics(metrics._empty_record())
        invalid = dict(metrics._empty_record())
        invalid["passed"] = 0
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(invalid)

    def test_available_metrics_accept_unknown_counts_but_reject_bad_types(self) -> None:
        record = {
            "schemaVersion": 1,
            "modifiedBy": metrics.MODIFIED_BY,
            "available": True,
            "runUrl": "https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/123",
            "commit": "c" * 40,
            "conclusion": "success",
            "completedAt": "2026-12-22T03:00:00.123Z",
            "passed": None,
            "skipped": None,
            "failed": None,
            "durationSeconds": 0.0,
        }
        verify_output._validate_test_metrics(record)
        invalid = dict(record, passed=True, skipped=0, failed=0)
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(invalid)
        invalid = dict(record, runUrl="https://example.invalid/actions/runs/123")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(invalid)
        invalid = dict(record, completedAt="2026-12-22T03:00Z")
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(invalid)
        numeric = dict(record, passed=10, skipped=2, failed=0)
        verify_output._validate_test_metrics(numeric)
        partial = dict(record, passed=10, skipped=None, failed=0)
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(partial)
        non_finite = dict(record, durationSeconds=float("nan"))
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(non_finite)
        non_finite = dict(record, durationSeconds=float("inf"))
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_test_metrics(non_finite)
        large_integer = dict(record, durationSeconds=10 ** 1000)
        verify_output._validate_test_metrics(large_integer)

    def test_sbom_is_rebuilt_from_source_commit_and_recorded_timestamp(self) -> None:
        source = self.root / "source"
        source.mkdir()
        bom = _make_bom()
        _write_bytes(self.root, "out/docs/sbom.cdx.json", sbom.render_bom(bom))
        with mock.patch.object(verify_output.sbom, "build_bom", return_value=bom) as build:
            verify_output._validate_sbom(self.root / "out", source, SOURCE_COMMIT)
            build.assert_called_once_with(source, timestamp="2026-12-22T03:00:00Z")
        mismatch = _make_bom("d" * 40)
        _write_bytes(self.root, "out/docs/sbom.cdx.json", sbom.render_bom(mismatch))
        with mock.patch.object(verify_output.sbom, "build_bom", return_value=mismatch):
            with self.assertRaises(verify_output.VerificationError):
                verify_output._validate_sbom(self.root / "out", source, SOURCE_COMMIT)

    def test_sbom_rejects_invalid_timestamp_before_rebuild(self) -> None:
        source = self.root / "source"
        source.mkdir()
        bom = _make_bom()
        bom["metadata"]["timestamp"] = "2026-99-99T03:00:00Z"
        _write_bytes(self.root, "out/docs/sbom.cdx.json", sbom.render_bom(bom))
        with mock.patch.object(verify_output.sbom, "build_bom") as build:
            with self.assertRaises(verify_output.VerificationError):
                verify_output._validate_sbom(self.root / "out", source, SOURCE_COMMIT)
            build.assert_not_called()


class OutputTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _complete_inventory(self, root: Path) -> tuple[pages_output.FilePlan, ...]:
        planned = b"source bytes"
        _write_bytes(root, "index.html", planned)
        plans = (_plan("index.html", planned),)
        for relative in verify_output.REQUIRED_EXTRA_FILES:
            _write_bytes(root, relative, b"x")
        return plans

    def test_accepts_exact_plan_plus_only_seven_generated_paths(self) -> None:
        root = self.root / "out"
        root.mkdir()
        plans = self._complete_inventory(root)
        files, directories = verify_output._scan_tree(root)
        by_path, total = verify_output._verify_inventory(root, plans, files, directories)
        self.assertEqual(set(by_path), {"index.html"})
        self.assertGreater(total, 0)

    def test_rejects_unknown_file(self) -> None:
        root = self.root / "out"
        root.mkdir()
        plans = self._complete_inventory(root)
        _write_bytes(root, "internal/notes.txt", b"not public")
        files, directories = verify_output._scan_tree(root)
        with self.assertRaises(verify_output.VerificationError):
            verify_output._verify_inventory(root, plans, files, directories)

    def test_rejects_hardlinked_output_files(self) -> None:
        root = self.root / "out"
        root.mkdir()
        outside = self.root / "outside.bin"
        outside.write_bytes(b"shared")
        try:
            os.link(outside, root / "linked.bin")
        except OSError as error:
            self.skipTest("Hard links are unavailable: " + str(error))
        with self.assertRaises(verify_output.VerificationError):
            verify_output._scan_tree(root)

    def test_rejects_symlinked_output_entry(self) -> None:
        root = self.root / "out"
        root.mkdir()
        outside = self.root / "outside.bin"
        outside.write_bytes(b"private")
        try:
            (root / "linked.bin").symlink_to(outside)
        except OSError as error:
            self.skipTest("Symbolic links are unavailable: " + str(error))
        with self.assertRaises(verify_output.VerificationError):
            verify_output._scan_tree(root)

    def test_rejects_output_nested_under_either_checkout(self) -> None:
        source = self.root / "source"
        site = self.root / "site"
        source.mkdir()
        site.mkdir()
        nested = source / "artifact"
        nested.mkdir()
        with self.assertRaises(verify_output.VerificationError):
            verify_output._validate_roots(nested, source, site)

    def test_rejects_duplicate_json_keys(self) -> None:
        with self.assertRaises(verify_output.VerificationError):
            verify_output._json_bytes(b'{"available":false,"available":true}')


class EndToEndVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _make_valid_output(self) -> tuple[Path, Path, Path, tuple[pages_output.FilePlan, ...], dict[str, object]]:
        out = self.root / "out"
        source = self.root / "source"
        site = self.root / "site"
        out.mkdir()
        source.mkdir()
        site.mkdir()
        planned: dict[str, bytes] = {"index.html": b"verified source bytes\n"}
        for locale in verify_output.EXPECTED_LOCALES:
            local_root: dict[str, object] = {
                "locale": locale,
                "schemaVersion": 1,
                "status": "source-complete" if locale == "en" else "translated",
                "messages": {"common.key": "Text"},
            }
            if locale != "en":
                local_root["websiteIssuesBy"] = {}
            planned[f"assets/locales/{locale}.json"] = (
                json.dumps(local_root, ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8")
            policy_root: dict[str, object] = {
                "locale": locale,
                "modifiedBy": "OpenAI-Codex_test",
                "messages": {"p0": "Policy text"},
            }
            if locale != "en":
                policy_root["websiteIssuesBy"] = {}
            planned[f"assets/policies/{locale}.json"] = (
                json.dumps(policy_root, ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8")
        film_strings = {
            "version": 1,
            "modifiedBy": "OpenAI-Codex_test",
            "translatedBy": "OpenAI-Codex_test",
            "messages": {
                locale: {"title01": "Film"}
                for locale in verify_output.EXPECTED_LOCALES
            },
        }
        planned["assets/film-strings.json"] = (
            json.dumps(film_strings, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        videos: list[dict[str, object]] = []
        cue = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nCaption.\n"
        for film_id in FILM_IDS:
            videos.append({"id": film_id, "vtt": f"{film_id}/master.vtt"})
            planned[f"videos/{film_id}/master.vtt"] = cue
            for locale in verify_output.EXPECTED_LOCALES - {"en"}:
                planned[f"assets/film-captions/{film_id}/{locale}.vtt"] = cue
        videos.append({"id": "05-hero", "vtt": None})
        manifest = {"version": 1, "videos": videos}
        planned["videos/manifest.json"] = (
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")

        for relative, raw in planned.items():
            _write_bytes(out, relative, raw)
        plans = tuple(_plan(relative, raw) for relative, raw in planned.items())
        _write_release_outputs(out)
        _write_json(out, "data/tests.json", metrics._empty_record())
        bom = _make_bom()
        _write_bytes(out, "docs/sbom.cdx.json", sbom.render_bom(bom))
        return out, source, site, plans, bom

    def test_complete_output_matches_plan_and_all_cross_file_contracts(self) -> None:
        out, source, site, plans, bom = self._make_valid_output()
        with (
            mock.patch.object(
                verify_output.pages_output,
                "build_plan",
                return_value=(SOURCE_COMMIT, WEBSITE_COMMIT, plans, ()),
            ) as build_plan,
            mock.patch.object(verify_output.sbom, "build_bom", return_value=bom),
        ):
            report = verify_output.verify_output(out, source, site)
        self.assertEqual(report.source_commit, SOURCE_COMMIT)
        self.assertEqual(report.website_commit, WEBSITE_COMMIT)
        self.assertEqual(report.file_count, len(plans) + len(verify_output.REQUIRED_EXTRA_FILES))
        self.assertEqual(build_plan.call_count, 1)
        dummy = build_plan.call_args.args[2]
        self.assertFalse(dummy.exists())

    def test_rejects_plan_hash_drift(self) -> None:
        out, source, site, plans, bom = self._make_valid_output()
        (out / "index.html").write_bytes(b"changed after packaging")
        with (
            mock.patch.object(
                verify_output.pages_output,
                "build_plan",
                return_value=(SOURCE_COMMIT, WEBSITE_COMMIT, plans, ()),
            ),
            mock.patch.object(verify_output.sbom, "build_bom", return_value=bom),
        ):
            with self.assertRaises(verify_output.VerificationError):
                verify_output.verify_output(out, source, site)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode03
# OpenAI-Codex_verify_pages45
# OpenAI-Codex_SourceCode03
