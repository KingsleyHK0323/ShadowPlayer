"""Offline mock tests for the ShadowPlayer release metadata contract."""

# Modified by: OpenAI-Codex_GitHubREPOManager01

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from urllib.request import Request


import release_data


PUBLISHED = "2026-12-20T12:00:00Z"


def _checksum(value: str) -> str:
    return value * 64


def _release(tag: str = "v1.0.0", release_id: int = 100, *, include_sums: bool = True) -> tuple[dict[str, object], bytes]:
    historical = release_data.IDENTITIES.get(tag)
    if historical is not None:
        title, version, channel, setup_name, msi_name = historical
    else:
        raw_version = tag[9:] if tag.startswith("Snapshot-") else tag
        version = raw_version[1:] if raw_version.startswith("v") else raw_version
        channel = "snapshot" if tag.startswith("Snapshot-") else "release"
        title = f"Snapshot v{version}" if channel == "snapshot" else f"ShadowPlayer {version}"
        identity = release_data._identity(tag, title)
        setup_name = identity["setup"]
        msi_name = identity["msi"]
        if not isinstance(setup_name, str) or not isinstance(msi_name, str):
            raise AssertionError("The test release tag did not resolve to installer names.")
    setup_hash = _checksum("a")
    msi_hash = _checksum("b")
    sums = (
        f"{msi_hash}  {msi_name}\n{setup_hash}  {setup_name}\n"
    ).encode("ascii")
    assets: list[dict[str, object]] = [
        {
            "id": release_id * 10 + 1,
            "name": setup_name,
            "size": 1024,
            "browser_download_url": release_data._asset_url(tag, setup_name),
            "digest": f"sha256:{setup_hash}",
        },
        {
            "id": release_id * 10 + 2,
            "name": msi_name,
            "size": 2048,
            "browser_download_url": release_data._asset_url(tag, msi_name),
            "digest": f"sha256:{msi_hash}",
        },
    ]
    if include_sums:
        assets.append(
            {
                "id": release_id * 10 + 3,
                "name": "SHA256SUMS.txt",
                "size": len(sums),
                "browser_download_url": release_data._asset_url(tag, "SHA256SUMS.txt"),
                "digest": "sha256:" + hashlib.sha256(sums).hexdigest(),
            }
        )
    record = {
        "id": release_id,
        "tag_name": tag,
        "html_url": f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/{tag}",
        "name": title,
        "draft": False,
        "prerelease": False,
        "published_at": PUBLISHED,
        "assets": assets,
        "body": "Untrusted release prose is deliberately ignored.",
    }
    return record, sums


# OpenAI-Codex_SourceCode03: Pin independently verified release metadata in the fixture.
def _dual_platform_snapshot() -> tuple[dict[str, object], bytes]:
    tag = "Snapshot-v1.1.0"
    record, sums = _release(tag, 501109956)
    linux_assets = [
        {
            "id": asset_id,
            "name": name,
            "state": "uploaded",
            "size": size,
            "browser_download_url": release_data._asset_url(tag, name),
            "digest": "sha256:" + digest,
        }
        for asset_id, name, size, digest in (
            (1024, "ShadowPlayer_1.1.0_amd64.deb", 36046960, "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf"),
            (1025, "ShadowPlayer_1.1.0_linux-x86_64.tar.gz", 49760598, "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f"),
            (1026, "SHA256SUMS-linux-x86_64.txt", 200, "017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3"),
        )
    ]
    return {
        **record,
        "name": "Snapshot Version 1.1.0",
        "assets": [*record["assets"], *linux_assets],
    }, sums


def _encode(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _build(
    latest_status: int,
    latest: dict[str, object] | None,
    releases: list[dict[str, object]],
    checksum_by_tag: dict[str, bytes] | None = None,
) -> dict[str, bytes]:
    responses = {
        release_data.API_PATH_LATEST: (
            latest_status,
            _encode(latest) if latest is not None else b"",
        ),
        release_data.API_PATH_LIST: (200, _encode(releases)),
    }
    checksums = checksum_by_tag or {}

    def api_get(path: str) -> tuple[int, bytes]:
        return responses[path]

    def checksum_get(url: str, limit: int) -> bytes:
        if limit != release_data.CHECKSUM_MAX_BYTES:
            raise AssertionError("Unexpected checksum size limit.")
        for tag, body in checksums.items():
            if url == release_data._asset_url(tag, "SHA256SUMS.txt"):
                return body
            if url == release_data._asset_url(tag, "SHA256SUMS-linux-x86_64.txt") and tag + "/linux" in checksums:
                return checksums[tag + "/linux"]
        raise AssertionError("Unexpected checksum URL.")

    return release_data.build_documents(api_get, checksum_get)


class ReleaseDataTests(unittest.TestCase):
    def test_no_release_requires_latest_404_and_empty_public_list(self) -> None:
        outputs = _build(404, None, [])
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        listing = json.loads(outputs["data/releases.json"])
        self.assertFalse(latest["available"])
        self.assertEqual(latest["channel"], "unknown")
        self.assertIsNone(latest["version"])
        self.assertEqual(latest["url"], release_data.RELEASES_URL)
        self.assertFalse(latest["verified"])
        self.assertEqual(listing["releases"], [])
        self.assertIsNone(version["downloadUrl"])
        self.assertIn(b"<feed", outputs["releases.atom"])

    def test_latest_api_failure_does_not_fall_back_to_empty(self) -> None:
        with self.assertRaises(release_data.ReleaseDataError):
            _build(503, None, [])

    def test_release_page_url_must_match_fixed_repository_and_tag(self) -> None:
        record, sums = _release()
        altered = dict(record)
        altered["html_url"] = "https://evil.example/releases/tag/v1.0.0"
        with self.assertRaisesRegex(release_data.ReleaseDataError, "page URL"):
            _build(200, altered, [altered], {"v1.0.0": sums})

    def test_latest_and_list_must_match(self) -> None:
        listed, _ = _release()
        latest = dict(listed)
        latest["name"] = "Changed after list response"
        with self.assertRaisesRegex(release_data.ReleaseDataError, "differs"):
            _build(200, latest, [listed])

    def test_valid_checksum_list_and_digests_enable_formal_download(self) -> None:
        record, sums = _release()
        outputs = _build(200, record, [record], {"v1.0.0": sums})
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        self.assertTrue(latest["verified"])
        self.assertEqual(latest["channel"], "release")
        self.assertEqual(latest["version"], "1.0.0")
        self.assertEqual(version["downloadUrl"], latest["assets"][0]["url"])
        self.assertEqual(version["sha256"], _checksum("a"))
        self.assertEqual([asset["kind"] for asset in latest["assets"]], ["setup", "msi", "checksums"])

    def test_checksum_mismatch_blocks_document_generation(self) -> None:
        record, sums = _release()
        changed = sums.replace(_checksum("a").encode("ascii"), _checksum("c").encode("ascii"))
        altered = dict(record)
        altered["assets"] = [dict(asset) for asset in record["assets"]]
        altered["assets"][-1]["digest"] = "sha256:" + hashlib.sha256(changed).hexdigest()
        with self.assertRaisesRegex(release_data.ReleaseDataError, "disagree"):
            _build(200, altered, [altered], {"v1.0.0": changed})

    def test_checksum_size_mismatch_blocks_document_generation(self) -> None:
        record, sums = _release()
        altered = dict(record)
        altered["assets"] = [dict(asset) for asset in record["assets"]]
        altered["assets"][-1]["size"] += 1
        with self.assertRaisesRegex(release_data.ReleaseDataError, "size"):
            _build(200, altered, [altered], {"v1.0.0": sums})

    def test_missing_installers_preserve_identity_without_fallback(self) -> None:
        for tag in ("v1.0.0", "Snapshot-v1.0.1", "latest", "Snapshot-v1.1.0"):
            for missing in ((0,), (1,), (0, 1)):
                with self.subTest(tag=tag, missing=missing):
                    record, sums = _release(tag, 110)
                    record["assets"] = [asset for index, asset in enumerate(record["assets"]) if index not in missing]
                    older, older_sums = _release("v9.9.9", 999)
                    older["published_at"] = "2026-12-19T12:00:00Z"
                    outputs = _build(200, record, [record, older], {tag: sums, "v9.9.9": older_sums})
                    latest = json.loads(outputs["data/latest-release.json"])
                    version = json.loads(outputs["version.json"])
                    self.assertEqual(latest["tag"], tag)
                    self.assertFalse(latest["verified"])
                    self.assertEqual([asset["kind"] for asset in latest["assets"]], ["checksums"])
                    self.assertIsNone(version["downloadUrl"])
                    self.assertIsNone(version["sha256"])
                    self.assertIn(tag.encode("ascii"), outputs["releases.atom"])

    def test_missing_pair_still_validates_present_assets_and_manifest(self) -> None:
        record, sums = _release("Snapshot-v1.1.0", 110)
        record["assets"].pop(1)
        tag = record["tag_name"]
        for field, value in (("browser_download_url", "https://example.invalid/setup.exe"),
                             ("digest", "sha256:" + _checksum("c")), ("size", 0)):
            with self.subTest(field=field):
                altered = {**record, "assets": [dict(asset) for asset in record["assets"]]}
                altered["assets"][0][field] = value
                with self.assertRaises(release_data.ReleaseDataError):
                    _build(200, altered, [altered], {tag: sums})
        altered = {**record, "assets": [dict(asset) for asset in record["assets"]]}
        malformed = sums.replace(b"ShadowPlayer_1.1.0", b"ShadowPlayer_9.9.9")
        altered["assets"][-1]["digest"] = "sha256:" + hashlib.sha256(malformed).hexdigest()
        altered["assets"][-1]["size"] = len(malformed)
        with self.assertRaises(release_data.ReleaseDataError):
            _build(200, altered, [altered], {tag: malformed})

    def test_historical_release_rejects_duplicate_asset_identity(self) -> None:
        latest, latest_sums = _release("Snapshot-v1.1.0", 110)
        older, older_sums = _release("v1.0.0", 100)
        older["published_at"] = "2026-12-19T12:00:00Z"
        older["assets"][1]["id"] = older["assets"][0]["id"]
        with self.assertRaisesRegex(release_data.ReleaseDataError, "duplicate asset"):
            _build(200, latest, [latest, older], {"Snapshot-v1.1.0": latest_sums, "v1.0.0": older_sums})

    def test_unlisted_assets_still_require_safe_metadata(self) -> None:
        record, sums = _dual_platform_snapshot()
        tag = record["tag_name"]
        for field, value in (("browser_download_url", "https://example.invalid/package"),
                             ("digest", "sha256:invalid"), ("size", 0)):
            with self.subTest(field=field):
                altered = {**record, "assets": [dict(asset) for asset in record["assets"]]}
                altered["assets"][-1][field] = value
                with self.assertRaises(release_data.ReleaseDataError):
                    _build(200, altered, [altered], {tag: sums})

    def test_missing_checksum_is_explicitly_unverified(self) -> None:
        record, _ = _release(include_sums=False)
        outputs = _build(200, record, [record])
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        self.assertFalse(latest["verified"])
        self.assertEqual(latest["assets"][0]["sha256"], _checksum("a"))
        self.assertIsNone(version["downloadUrl"])
        self.assertIsNone(version["sha256"])

    def test_verified_snapshot_remains_available_for_learning_preparation(self) -> None:
        record, sums = _release("Snapshot-v1.0.1", 101)
        outputs = _build(200, record, [record], {"Snapshot-v1.0.1": sums})
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        self.assertEqual(latest["channel"], "snapshot")
        self.assertEqual(latest["version"], "1.0.1")
        self.assertTrue(latest["verified"])
        self.assertEqual(version["channel"], "snapshot")
        self.assertTrue(version["verified"])
        self.assertEqual(version["downloadUrl"], latest["assets"][0]["url"])
        self.assertEqual(version["sha256"], _checksum("a"))

    def test_legacy_latest_identity_is_preserved_but_download_is_closed(self) -> None:
        record, sums = _release("latest", 99)
        outputs = _build(200, record, [record], {"latest": sums})
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        self.assertEqual(latest["channel"], "legacy")
        self.assertEqual(latest["version"], "0.0.1")
        self.assertEqual(
            [asset["name"] for asset in latest["assets"]],
            [
                "ShadowPlayer_0.0.1_win-setup.exe",
                "ShadowPlayer_0.0.1_win_en-US.msi",
                "SHA256SUMS.txt",
            ],
        )
        self.assertIsNone(version["downloadUrl"])
        self.assertIsNone(version["sha256"])
        self.assertIn(b"Legacy Windows release", outputs["releases.atom"])

    def test_historical_tag_title_is_exactly_allowlisted(self) -> None:
        with self.assertRaisesRegex(release_data.ReleaseDataError, "title"):
            release_data._identity("v1.0.0", "ShadowPlayer 1.0.0 Public Beta")

    def test_snapshot_110_accepts_both_exact_titles_with_one_atom_display_title(self) -> None:
        tag = "Snapshot-v1.1.0"
        record, sums = _release(tag, 110)
        historical, historical_sums = _release("Snapshot-v1.0.1", 101)
        checksums = {tag: sums, "Snapshot-v1.0.1": historical_sums}
        outputs_by_title = []
        for title in ("Snapshot Version 1.1.0", "Snapshot v1.1.0"):
            with self.subTest(title=title):
                listed = {**record, "name": title}
                outputs = _build(200, listed, [listed, historical], checksums)
                outputs_by_title.append(outputs)
                latest = json.loads(outputs["data/latest-release.json"])
                version = json.loads(outputs["version.json"])
                self.assertEqual((latest["tag"], latest["version"], latest["channel"]), (tag, "1.1.0", "snapshot"))
                self.assertTrue(latest["verified"])
                self.assertEqual(
                    [asset["name"] for asset in latest["assets"]],
                    ["ShadowPlayer_1.1.0_x64-setup.exe", "ShadowPlayer_1.1.0_x64_en-US.msi", "SHA256SUMS.txt"],
                )
                self.assertEqual(version["downloadUrl"], release_data._asset_url(tag, "ShadowPlayer_1.1.0_x64-setup.exe"))
                self.assertEqual(version["sha256"], _checksum("a"))
                atom = outputs["releases.atom"]
                self.assertIn(b"<title>Snapshot Version 1.1.0</title>", atom)
                self.assertIn(b"<title>Snapshot v1.0.1</title>", atom)
                self.assertNotIn(b"<title>Snapshot v1.1.0</title>", atom)
        self.assertEqual(outputs_by_title[0], outputs_by_title[1])

    def test_snapshot_110_dual_platform_asset_order_preserves_all_documents(self) -> None:
        record, sums = _dual_platform_snapshot()
        tag = record["tag_name"]
        assets = record["assets"]
        reordered = {**record, "assets": [assets[index] for index in (5, 2, 0, 4, 1, 3)]}
        expected = _build(200, record, [record], {tag: sums})
        for latest, listed in ((reordered, record), (record, reordered)):
            with self.subTest(latest_reordered=latest is reordered):
                self.assertEqual(_build(200, latest, [listed], {tag: sums}), expected)

        latest = json.loads(expected["data/latest-release.json"])
        version = json.loads(expected["version.json"])
        self.assertTrue(latest["verified"])
        self.assertEqual(
            [(asset["name"], asset["sha256"]) for asset in latest["assets"]],
            [
                ("ShadowPlayer_1.1.0_x64-setup.exe", _checksum("a")),
                ("ShadowPlayer_1.1.0_x64_en-US.msi", _checksum("b")),
                ("SHA256SUMS.txt", hashlib.sha256(sums).hexdigest()),
            ],
        )
        self.assertEqual(version["downloadUrl"], latest["assets"][0]["url"])
        self.assertEqual(version["sha256"], _checksum("a"))
        self.assertIn(b"<title>Snapshot Version 1.1.0</title>", expected["releases.atom"])

    def test_snapshot_110_rejects_linux_asset_mismatches_in_either_response(self) -> None:
        record, sums = _dual_platform_snapshot()
        tag = record["tag_name"]
        assets = record["assets"]
        linux_checksum = assets[-1]
        changes = {
            "id": 1099,
            "name": "different-linux-checksums.txt",
            "size": linux_checksum["size"] + 1,
            "browser_download_url": release_data._asset_url(tag, "different-linux-checksums.txt"),
            "digest": "sha256:" + _checksum("f"),
        }
        variants = {
            field: [*assets[:-1], {**linux_checksum, field: value}]
            for field, value in changes.items()
        }
        variants["missing"] = assets[:-1]
        variants["extra"] = [
            *assets,
            {
                **linux_checksum,
                "id": 1100,
                "name": "extra-linux-checksums.txt",
                "browser_download_url": release_data._asset_url(tag, "extra-linux-checksums.txt"),
            },
        ]
        for change, changed_assets in variants.items():
            altered = {**record, "assets": list(reversed(changed_assets))}
            for latest, listed in ((altered, record), (record, altered)):
                with self.subTest(change=change, latest_altered=latest is altered):
                    with self.assertRaisesRegex(release_data.ReleaseDataError, "metadata differs"):
                        _build(200, latest, [listed], {tag: sums})

    def test_snapshot_111_requires_both_exact_platform_groups(self) -> None:
        pin = release_data.SNAPSHOT_111_RELEASE
        tag = pin["tag"]
        record, _ = _release(tag, pin["id"])
        record["name"] = "Snapshot Version 1.1.1"
        record["assets"] = [
            {"id": pin["assetIds"][a["name"]], "name": a["name"], "size": a["size"],
             "state": "uploaded", "browser_download_url": a["url"], "digest": "sha256:" + a["sha256"]}
            for a in (*pin["windowsAssets"], *pin["linuxAssets"])
        ]
        windows = (pin["windowsAssets"][1]["sha256"] + "  " + pin["windowsAssets"][1]["name"] + "\n"
                   + pin["windowsAssets"][0]["sha256"] + "  " + pin["windowsAssets"][0]["name"] + "\n").encode("ascii")
        linux = "".join(a["sha256"] + "  " + a["name"] + "\n" for a in pin["linuxAssets"][:2]).encode("ascii")
        sums = {tag: windows, tag + "/linux": linux}
        outputs = _build(200, record, [record], sums)
        version = json.loads(outputs["version.json"])
        self.assertEqual(version["linuxAssets"], list(pin["linuxAssets"]))
        self.assertTrue(version["verified"])
        self.assertIn(b"<title>Snapshot Version 1.1.1</title>", outputs["releases.atom"])
        self.assertNotIn(b"<title>Snapshot v1.1.1</title>", outputs["releases.atom"])
        for index in range(6):
            for field, value in (("size", True), ("digest", "sha256:" + "0" * 64), ("state", "open"), ("id", 1)):
                assets = [dict(a) for a in record["assets"]]
                assets[index][field] = value
                changed = {**record, "assets": assets}
                with self.subTest(index=index, field=field):
                    with self.assertRaises(release_data.ReleaseDataError):
                        _build(200, changed, [changed], sums)
        with self.assertRaises(release_data.ReleaseDataError):
            _build(200, record, [record], {**sums, tag + "/linux": linux[:-1]})

    def test_snapshot_110_linux_group_requires_exact_uploaded_release(self) -> None:
        record, sums = _dual_platform_snapshot()
        tag = record["tag_name"]
        outputs = _build(200, record, [record], {tag: sums})
        version = json.loads(outputs["version.json"])
        self.assertEqual(
            [(a["kind"], a["name"], a["sha256"], a["size"]) for a in version["linuxAssets"]],
            [
                ("deb", "ShadowPlayer_1.1.0_amd64.deb", "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf", 36046960),
                ("tar", "ShadowPlayer_1.1.0_linux-x86_64.tar.gz", "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f", 49760598),
                ("linuxChecksums", "SHA256SUMS-linux-x86_64.txt", "017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3", 200),
            ],
        )
        self.assertNotIn("linuxAssets", json.loads(outputs["data/latest-release.json"]))
        self.assertNotIn("linuxAssets", json.loads(outputs["data/releases.json"])["releases"][0])
        windows_only = {**record, "assets": record["assets"][:3]}
        wrong_id = {**record, "id": record["id"] + 1}
        for incomplete in (windows_only, wrong_id):
            with self.subTest(incomplete=incomplete["id"]):
                result = _build(200, incomplete, [incomplete], {tag: sums})
                self.assertNotIn("linuxAssets", json.loads(result["version.json"]))
        # OpenAI-Codex_SourceCode03: Reject malformed metadata before checking the pin.
        for field, value in (
            ("size", True), ("size", 36046960.0), ("size", 0), ("digest", "invalid"),
            ("browser_download_url", "https://example.invalid/file"),
        ):
            changed = {**record["assets"][3], field: value}
            altered = {**record, "assets": [*record["assets"][:3], changed, *record["assets"][4:]]}
            with self.subTest(field=field, value=value):
                with self.assertRaises(release_data.ReleaseDataError):
                    _build(200, altered, [altered], {tag: sums})
        for field, value in (
            ("state", "open"), ("size", 36046961), ("digest", "sha256:" + "0" * 64),
            ("name", "ShadowPlayer_other.deb"),
        ):
            changed = {**record["assets"][3], field: value}
            if field == "name":
                changed["browser_download_url"] = release_data._asset_url(tag, value)
            altered = {**record, "assets": [*record["assets"][:3], changed, *record["assets"][4:]]}
            with self.subTest(field=field, value=value):
                result = _build(200, altered, [altered], {tag: sums})
                self.assertNotIn("linuxAssets", json.loads(result["version.json"]))
        state_changed = {**record["assets"][3], "state": "open"}
        listed = {**record, "assets": [*record["assets"][:3], state_changed, *record["assets"][4:]]}
        for latest, listing in ((record, listed), (listed, record)):
            result = _build(200, latest, [listing], {tag: sums})
            self.assertNotIn("linuxAssets", json.loads(result["version.json"]))

    def test_snapshot_110_rejects_duplicate_linux_assets_even_in_both_responses(self) -> None:
        record, sums = _dual_platform_snapshot()
        tag = record["tag_name"]
        assets = record["assets"]
        linux_checksum = assets[-1]
        for duplicated in (
            [*assets, dict(linux_checksum)],
            [*assets[:-1], {**linux_checksum, "id": assets[-2]["id"]}],
            [*assets[:-1], {**linux_checksum, "name": assets[-2]["name"]}],
        ):
            altered = {**record, "assets": duplicated}
            for latest, listed in ((altered, record), (record, altered), (altered, altered)):
                with self.subTest(duplicate=duplicated[-1]["name"], latest_altered=latest is altered):
                    with self.assertRaisesRegex(release_data.ReleaseDataError, "duplicate asset"):
                        _build(200, latest, [listed], {tag: sums})

    def test_snapshot_110_title_exception_is_exact_and_does_not_cross_tags(self) -> None:
        rejected = (
            ("Snapshot-v1.1.0", "snapshot Version 1.1.0"),
            ("Snapshot-v1.1.0", "Snapshot version 1.1.0"),
            ("Snapshot-v1.1.0", "Snapshot Versoin 1.1.0"),
            ("Snapshot-v1.1.0", "Snapshot Version 1.1.0 "),
            ("Snapshot-v1.1.0", "Snapshot Version 1.0.3"),
            ("Snapshot-v1.1.0", "ShadowPlayer 1.1.0"),
            ("Snapshot-v1.0.1", "Snapshot Version 1.0.1"),
            ("Snapshot-v1.0.3", "Snapshot Version 1.0.3"),
            ("Snapshot-v1.0.3", "Snapshot Version 1.1.0"),
            ("v1.1.0", "Snapshot Version 1.1.0"),
        )
        for tag, title in rejected:
            with self.subTest(tag=tag, title=title):
                with self.assertRaisesRegex(release_data.ReleaseDataError, "title"):
                    release_data._identity(tag, title)
        unknown = release_data._identity("snapshot-v1.1.0", "Snapshot Version 1.1.0")
        self.assertEqual(unknown, {"version": None, "channel": "unknown", "setup": None, "msi": None})

    def test_snapshot_110_new_title_preserves_publication_and_metadata_checks(self) -> None:
        tag = "Snapshot-v1.1.0"
        old_title_record, sums = _release(tag, 110)
        new_title_record = {**old_title_record, "name": "Snapshot Version 1.1.0"}
        with self.assertRaisesRegex(release_data.ReleaseDataError, "metadata differs"):
            _build(200, new_title_record, [old_title_record], {tag: sums})

        for flag in ("draft", "prerelease"):
            with self.subTest(flag=flag):
                unpublished = {**new_title_record, flag: True}
                with self.assertRaisesRegex(release_data.ReleaseDataError, "public stable"):
                    _build(200, unpublished, [unpublished], {tag: sums})

        wrong_page = {**new_title_record, "html_url": "https://example.invalid/releases/tag/Snapshot-v1.1.0"}
        with self.assertRaisesRegex(release_data.ReleaseDataError, "page URL"):
            _build(200, wrong_page, [wrong_page], {tag: sums})

        tampered_sums = sums.replace(_checksum("a").encode("ascii"), _checksum("c").encode("ascii"))
        with self.assertRaisesRegex(release_data.ReleaseDataError, "digest does not match"):
            _build(200, new_title_record, [new_title_record], {tag: tampered_sums})

    def test_future_version_tags_use_fixed_assets_and_versioned_atom_titles(self) -> None:
        record, sums = _release("v2.3.4", 234)
        outputs = _build(200, record, [record], {"v2.3.4": sums})
        latest = json.loads(outputs["data/latest-release.json"])
        self.assertEqual(latest["channel"], "release")
        self.assertEqual(latest["version"], "2.3.4")
        self.assertEqual(
            [asset["name"] for asset in latest["assets"]],
            [
                "ShadowPlayer_2.3.4_x64-setup.exe",
                "ShadowPlayer_2.3.4_x64_en-US.msi",
                "SHA256SUMS.txt",
            ],
        )
        self.assertIn(b"ShadowPlayer 2.3.4", outputs["releases.atom"])
        self.assertNotIn(b"ShadowPlayer 1.0.0", outputs["releases.atom"])

        snapshot, snapshot_sums = _release("Snapshot-v2.3.5", 235)
        snapshot_outputs = _build(200, snapshot, [snapshot], {"Snapshot-v2.3.5": snapshot_sums})
        self.assertEqual(json.loads(snapshot_outputs["data/latest-release.json"])["channel"], "snapshot")
        self.assertIn(b"Snapshot v2.3.5", snapshot_outputs["releases.atom"])
        self.assertNotIn(b"Snapshot v1.0.1", snapshot_outputs["releases.atom"])

    def test_all_three_github_digests_are_required_for_verified(self) -> None:
        record, sums = _release()
        altered = dict(record)
        altered["assets"] = [dict(asset) for asset in record["assets"]]
        altered["assets"][0]["digest"] = None
        outputs = _build(200, altered, [altered], {"v1.0.0": sums})
        latest = json.loads(outputs["data/latest-release.json"])
        version = json.loads(outputs["version.json"])
        self.assertFalse(latest["verified"])
        self.assertIsNone(version["downloadUrl"])
        self.assertIsNone(version["sha256"])

    def test_unknown_release_has_no_inferred_version_or_assets(self) -> None:
        record = {
            "id": 555,
            "tag_name": "future-2.0",
            "html_url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/future-2.0",
            "name": "An unrecognized title",
            "draft": False,
            "prerelease": False,
            "published_at": PUBLISHED,
            "assets": [
                {
                    "id": 5551,
                    "name": "ShadowPlayer_2.0.0_x64-setup.exe",
                    "size": 100,
                    "browser_download_url": "https://evil.example/setup.exe",
                    "digest": None,
                }
            ],
            "body": "</feed><script>untrusted</script>",
        }
        outputs = _build(200, record, [record])
        latest = json.loads(outputs["data/latest-release.json"])
        self.assertTrue(latest["available"])
        self.assertEqual(latest["channel"], "unknown")
        self.assertIsNone(latest["version"])
        self.assertEqual(latest["url"], release_data.RELEASES_URL)
        self.assertEqual(latest["assets"], [])
        version = json.loads(outputs["version.json"])
        self.assertIsNone(version["downloadUrl"])
        self.assertIsNone(version["sha256"])
        self.assertIn(b"/releases/tag/future-2.0", outputs["releases.atom"])
        self.assertNotIn(b"script", outputs["releases.atom"])
        self.assertNotIn(b"unrecognized title", outputs["releases.atom"])

    def test_latest_404_with_public_stable_release_is_inconsistent(self) -> None:
        record, _ = _release()
        with self.assertRaisesRegex(release_data.ReleaseDataError, "404"):
            _build(404, None, [record])

    def test_prereleases_are_excluded_and_release_feed_is_capped_at_ten(self) -> None:
        records: list[dict[str, object]] = []
        for index in range(12):
            records.append(
                {
                    "id": 200 + index,
                    "tag_name": f"future-{index}",
                    "html_url": f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/future-{index}",
                    "name": "Unrecognized",
                    "draft": False,
                    "prerelease": index == 1,
                    "published_at": f"2026-12-{20 - index:02d}T12:00:00Z",
                    "assets": [],
                }
            )
        latest = records[0]
        outputs = _build(200, latest, records)
        listing = json.loads(outputs["data/releases.json"])
        self.assertEqual(len(listing["releases"]), 10)
        self.assertNotIn("future-1", {item["tag"] for item in listing["releases"]})

    def test_checksum_parser_rejects_extra_and_duplicate_rows(self) -> None:
        expected = {"setup.exe", "installer.msi"}
        repeated = ("a" * 64 + "  setup.exe\n" + "b" * 64 + "  setup.exe\n").encode("ascii")
        with self.assertRaises(release_data.ReleaseDataError):
            release_data._parse_sums(repeated, expected)
        extra = ("a" * 64 + "  setup.exe\n" + "b" * 64 + "  installer.msi\n" + "c" * 64 + "  other.exe\n").encode("ascii")
        with self.assertRaises(release_data.ReleaseDataError):
            release_data._parse_sums(extra, expected)

    def test_output_writer_refuses_to_overwrite_existing_file(self) -> None:
        outputs = _build(404, None, [])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "version.json"
            existing.write_bytes(b"keep")
            with self.assertRaises(release_data.ReleaseDataError):
                release_data.write_outputs(root, outputs)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertFalse((root / "releases.atom").exists())

    def test_output_writer_creates_only_contract_files_with_utf8_lf(self) -> None:
        outputs = _build(404, None, [])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release_data.write_outputs(root, outputs)
            self.assertEqual(
                {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()},
                set(outputs),
            )
            for relative, expected in outputs.items():
                actual = (root / relative).read_bytes()
                self.assertEqual(actual, expected)
                self.assertNotIn(b"\r", actual)

    def test_checksum_url_is_fixed_to_repository_release_path(self) -> None:
        allowed = release_data._asset_url("v1.0.0", "SHA256SUMS.txt")
        self.assertTrue(release_data._checksum_url_safe(allowed))
        self.assertFalse(release_data._checksum_url_safe("https://evil.example/SHA256SUMS.txt"))
        self.assertFalse(release_data._checksum_url_safe(allowed + "?token=leak"))

    def test_checksum_redirect_rejects_external_host(self) -> None:
        handler = release_data._ChecksumRedirect()
        request = Request(release_data._asset_url("v1.0.0", "SHA256SUMS.txt"))
        with self.assertRaises(release_data.ReleaseDataError):
            handler.redirect_request(
                request, None, 302, "Found", {}, "https://evil.example/data"
            )

    def test_token_is_sent_only_to_github_api(self) -> None:
        class Response:
            def __init__(self, body: bytes, url: str) -> None:
                self.body = body
                self.url = url
                self.headers = {"Content-Length": str(len(body))}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def geturl(self) -> str:
                return self.url

            def getcode(self) -> int:
                return 200

            def read(self, size: int) -> bytes:
                return self.body[:size]

        class Opener:
            def __init__(self) -> None:
                self.requests: list[Request] = []

            def open(self, request: Request, timeout: int):
                self.requests.append(request)
                return Response(b"{}", request.full_url)

        opener = Opener()
        client = release_data.GitHubClient()
        checksum_url = release_data._asset_url("v1.0.0", "SHA256SUMS.txt")
        with mock.patch.dict(os.environ, {"GH_TOKEN": "ghs_mock_token"}):
            client = release_data.GitHubClient()
            with mock.patch.object(release_data, "build_opener", return_value=opener):
                client.api_get(release_data.API_PATH_LATEST)
                client.checksum_get(checksum_url, release_data.CHECKSUM_MAX_BYTES)
        api_headers = {key.lower(): value for key, value in opener.requests[0].header_items()}
        checksum_headers = {key.lower(): value for key, value in opener.requests[1].header_items()}
        self.assertEqual(api_headers["authorization"], "Bearer ghs_mock_token")
        self.assertNotIn("authorization", checksum_headers)
        self.assertNotIn("cookie", checksum_headers)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_release_data45
