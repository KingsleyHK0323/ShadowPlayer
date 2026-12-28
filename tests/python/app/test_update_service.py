"""Synthetic update service contracts. OpenAI-Codex_SourceCode02."""
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SC03b
# Signature: OpenAI-Codex_SC03c

import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from email.message import Message
from http.client import HTTPResponse
from pathlib import Path
from socket import gaierror
from ssl import SSLCertVerificationError
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.response import addinfourl

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import update_service as updates


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture(version="1.1.0", platform="windows", snapshot=False):
    tag = ("Snapshot-" if snapshot else "") + "v" + version
    names = (
        (f"ShadowPlayer_{version}_x64-setup.exe", f"ShadowPlayer_{version}_x64_en-US.msi")
        if platform == "windows" else
        (f"ShadowPlayer_{version}_amd64.deb", f"ShadowPlayer_{version}_linux-x86_64.tar.gz")
    )
    sums_name = "SHA256SUMS.txt" if platform == "windows" else "SHA256SUMS-linux-x86_64.txt"
    payloads = {name: ("synthetic " + name).encode() for name in names}
    payloads[sums_name] = "".join(f"{sha(payloads[n])}  {n}\n" for n in names).encode()
    root = f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/{tag}/"
    assets = [{"name": name, "size": len(data), "digest": "sha256:" + sha(data),
               "browser_download_url": root + name} for name, data in payloads.items()]
    release = {"tag_name": tag, "name": f"Snapshot v{version}" if snapshot else f"ShadowPlayer {version}",
               "draft": False, "prerelease": False, "assets": assets}
    return release, {root + name: data for name, data in payloads.items()}


class Transport:
    def __init__(self, releases, files):
        self.releases = releases
        self.files = files
        self.calls = []

    def open(self, url):
        self.calls.append(url)
        data = json.dumps(self.releases).encode() if url == updates.RELEASES_API else self.files[url]
        return io.BytesIO(data)


class BlockingBoundary:
    """Keep a substitute inside a known boundary until the test releases it."""

    def __init__(self):
        self.entered = Event()
        self.release = Event()

    def pause(self):
        self.entered.set()
        self.release.wait()


class LinuxDebOpenerTests(unittest.TestCase):
    """Check fixed opener eligibility with synthetic metadata. OpenAI-Codex_SourceCode02."""

    def test_fixed_opener_requires_a_trusted_executable_regular_file(self):
        for case in (
            "available", "missing", "directory", "link", "hardlink", "not_executable",
            "untrusted_file", "writable_file", "setuid_file", "untrusted_parent",
            "nonlocal", "access_denied", "access_error",
        ):
            with self.subTest(case=case):
                opener = Mock(spec=Path)
                opener.parents = (Mock(spec=Path),)
                opener.parents[0].lstat.return_value = SimpleNamespace(
                    st_mode=stat.S_IFDIR | 0o755, st_uid=int(case == "untrusted_parent"),
                )
                mode = {
                    "directory": stat.S_IFDIR | 0o755,
                    "link": stat.S_IFLNK | 0o777,
                    "not_executable": stat.S_IFREG | 0o644,
                    "writable_file": stat.S_IFREG | 0o775,
                    "setuid_file": stat.S_IFREG | stat.S_ISUID | 0o755,
                }.get(case, stat.S_IFREG | 0o755)
                opener.lstat.return_value = SimpleNamespace(
                    st_mode=mode, st_uid=int(case == "untrusted_file"),
                    st_nlink=2 if case == "hardlink" else 1,
                )
                if case == "missing":
                    opener.lstat.side_effect = FileNotFoundError
                with patch.object(updates, "_LINUX_DEB_OPENER", opener), \
                        patch.object(updates, "require_local_path") as local, \
                        patch.object(updates.os, "access") as access:
                    if case == "nonlocal":
                        local.side_effect = ValueError
                    access.return_value = case != "access_denied"
                    if case == "access_error":
                        access.side_effect = OSError
                    self.assertIs(updates._linux_deb_opener_available(), case == "available")
                    local.assert_called_once_with(opener)
                    if case in ("available", "access_denied", "access_error"):
                        access.assert_called_once_with(opener, os.X_OK, effective_ids=True)
                    else:
                        access.assert_not_called()


class UpdateServiceTests(unittest.TestCase):
    def service(self, platform="windows", snapshot=False, version="1.1.0"):
        release, files = fixture(version=version, platform=platform, snapshot=snapshot)
        transport = Transport([release], files)
        launcher = Mock()
        return updates.UpdateService(transport, launcher), transport, launcher, release

    def check(self, service, **kwargs):
        options = {"platform": "windows", "channel": "release", "consent": True}
        options.update(kwargs)
        return service.check("1.0.1", **options)

    def test_consent_and_cancel_precede_network(self):
        service, transport, _, _ = self.service()
        for consent in (False, None, 1, "yes"):
            with self.subTest(consent=consent), self.assertRaises(updates.UpdateError):
                self.check(service, consent=consent)
        with self.assertRaises(updates.UpdateError):
            self.check(service, cancel=lambda: True)
        self.assertEqual(transport.calls, [])

    @contextmanager
    def fail_request(self, transport, url, *, boundary, error, before_error=lambda: None):
        open_stream = transport.open

        def fail():
            before_error()
            raise error

        class ReadFailure(io.BytesIO):
            def read(self, size=-1):
                data = super().read(size)
                return data if data else fail()

        def open_with_failure(requested_url):
            if requested_url != url:
                return open_stream(requested_url)
            if boundary == "open":
                transport.calls.append(requested_url)
                fail()
            with open_stream(requested_url) as stream:
                return ReadFailure(stream.read())

        with patch.object(transport, "open", side_effect=open_with_failure):
            yield

    # OpenAI-Codex_SourceCode04: cover both metadata requests without transmitting anything.
    def test_connection_errors_are_fixed_at_release_and_checksum_boundaries(self):
        for asset in ("releases", "checksum"):
            for boundary in ("open", "read"):
                for error_type in (TimeoutError, gaierror, ConnectionResetError):
                    for wrapped in (False, True):
                        with self.subTest(asset=asset, boundary=boundary, reason=error_type, wrapped=wrapped):
                            service, transport, launcher, release = self.service()
                            checksum_url = release["assets"][-1]["browser_download_url"]
                            url = updates.RELEASES_API if asset == "releases" else checksum_url
                            error = error_type("private endpoint sample")
                            if wrapped:
                                error = URLError(error)
                            with self.fail_request(transport, url, boundary=boundary, error=error):
                                with self.assertRaises(updates.UpdateConnectionError) as raised:
                                    self.check(service)
                            self.assertEqual(str(raised.exception), "The update connection failed or timed out.")
                            self.assertIsNone(raised.exception.__cause__)
                            self.assertIsNone(raised.exception.__context__)
                            self.assertEqual(
                                transport.calls, [updates.RELEASES_API]
                                if asset == "releases" else [updates.RELEASES_API, checksum_url],
                            )
                            self.assertIsNone(service._offer)
                            launcher.assert_not_called()

    @contextmanager
    def http_error_response(self, *, close_error=None):
        # OpenAI-Codex_SourceCode04: track cleanup before the fixture's own finalizer.
        body = io.BytesIO(b"unused synthetic HTTP error body")
        error = HTTPError("https://invalid.example/private", 503, TimeoutError("private reason"), None, body)
        release = error.close
        try:
            with patch.object(error, "close", wraps=release, side_effect=close_error) as close, \
                    patch.object(body, "read", wraps=body.read) as read:
                yield error, close, read
        finally:
            if not body.closed:
                release()

    def test_http_tls_and_unclassified_url_reasons_keep_the_verification_failure(self):
        def assert_verification_failure(error):
            service, transport, _, _ = self.service()
            with self.fail_request(transport, updates.RELEASES_API, boundary="open", error=error):
                with self.assertRaises(updates.UpdateError) as raised:
                    self.check(service)
            self.assertIs(type(raised.exception), updates.UpdateError)
            self.assertEqual(str(raised.exception), "Update could not be verified.")
            self.assertEqual(transport.calls, [updates.RELEASES_API])
            self.assertIsNone(service._offer)

        for wrapped in (False, True):
            with self.subTest(wrapped=wrapped), self.http_error_response() as (error, close, read):
                assert_verification_failure(URLError(error) if wrapped else error)
                close.assert_called_once_with()
                read.assert_not_called()
                self.assertTrue(error.fp.closed)

        for error in (
            SSLCertVerificationError("private certificate detail"),
            URLError(SSLCertVerificationError("private certificate detail")),
            URLError(URLError(TimeoutError("private nested reason"))),
            URLError("private reason says timeout"),
            URLError(PermissionError("private path")),
            OSError("private reason says connection reset"),
        ):
            with self.subTest(reason=type(error)), patch.object(error, "close", create=True) as close:
                assert_verification_failure(error)
                close.assert_not_called()

    def test_http_error_close_failure_preserves_download_rejection_and_cancellation(self):
        for wrapped in (False, True):
            for cancelled in (False, True):
                with self.subTest(wrapped=wrapped, cancelled=cancelled):
                    service, transport, launcher, _ = self.service()
                    offer = self.check(service)
                    cancellation = updates.UpdateCancellation()
                    before_error = cancellation.set if cancelled else lambda: None
                    with tempfile.TemporaryDirectory() as folder, self.http_error_response(
                            close_error=OSError("private cleanup failure"),
                    ) as (error, close, read):
                        failure = URLError(error) if wrapped else error
                        with self.fail_request(transport, offer.url, boundary="read", error=failure,
                                               before_error=before_error):
                            with self.assertRaises(updates.UpdateError) as raised:
                                service.download(offer, folder, consent=True, cancel=cancellation)
                        self.assertIs(type(raised.exception), updates.UpdateError)
                        self.assertEqual(
                            str(raised.exception),
                            "Update cancelled." if cancelled else "Download could not be verified.",
                        )
                        close.assert_called_once_with()
                        read.assert_not_called()
                        self.assertEqual(transport.calls.count(offer.url), 1)
                        self.assertEqual(list(Path(folder).iterdir()), [])
                        self.assertIsNone(service._verified)
                        launcher.assert_not_called()

    def test_http_error_close_propagates_process_control(self):
        for exception_type in (KeyboardInterrupt, SystemExit):
            with self.subTest(exception_type=exception_type):
                service, transport, _, _ = self.service()
                close_error = exception_type()
                with self.http_error_response(close_error=close_error) as (error, close, read):
                    with self.fail_request(transport, updates.RELEASES_API, boundary="open", error=error):
                        with self.assertRaises(exception_type) as raised:
                            self.check(service)
                    self.assertIs(raised.exception, close_error)
                    close.assert_called_once_with()
                    read.assert_not_called()
                    self.assertEqual(transport.calls, [updates.RELEASES_API])
                    self.assertIsNone(service._offer)

    def test_version_channel_and_no_downgrade(self):
        service, transport, _, _ = self.service(snapshot=True, version="1.1.1")
        self.assertIsNone(self.check(service))
        offer = self.check(service, channel="snapshot")
        self.assertEqual((offer.version, offer.channel, offer.kind), ("1.1.1", "snapshot", "setup"))
        self.assertIsNone(service.check("1.1.1", platform="windows", channel="snapshot", consent=True))
        self.assertIsNone(service.check("2.0.0", platform="windows", channel="snapshot", consent=True))
        transport.calls.clear()
        for version in ("1.00.1", "vv1.0.1", "1.0", "../1.0.1", True):
            with self.subTest(version=version), self.assertRaises(updates.UpdateError):
                service.check(version, platform="windows", channel="release", consent=True)
        with self.assertRaises(updates.UpdateError):
            self.check(service, platform="other")
        with self.assertRaises(updates.UpdateError):
            self.check(service, channel="other")
        self.assertEqual(transport.calls, [])

    def test_stable_preferred_to_same_version_snapshot(self):
        stable, files = fixture("1.1.1")
        snapshot, more = fixture("1.1.1", snapshot=True)
        files.update(more)
        service = updates.UpdateService(Transport([snapshot, stable], files))
        self.assertEqual(self.check(service, channel="snapshot").tag, "v1.1.1")

    def test_snapshot_promotes_to_same_version_release_only(self):
        stable, files = fixture("1.0.1")
        snapshot, more = fixture("1.0.1", snapshot=True)
        files.update(more)
        service = updates.UpdateService(Transport([snapshot, stable], files))
        promoted = service.check("1.0.1", platform="windows", channel="snapshot", consent=True)
        self.assertEqual((promoted.tag, promoted.channel), ("v1.0.1", "release"))
        self.assertEqual(service.check("Snapshot-v1.0.1", platform="windows",
                                       channel="snapshot", consent=True).tag, "v1.0.1")
        self.assertIsNone(service.check("v1.0.1", platform="windows",
                                        channel="release", consent=True))
        for version, channel in (("Snapshot-v1.0.1", "release"), ("v1.0.1", "snapshot")):
            with self.subTest(version=version, channel=channel), self.assertRaises(updates.UpdateError):
                service.check(version, platform="windows", channel=channel, consent=True)
        self.assertIsNone(service.check("1.0.1", platform="windows", channel="release", consent=True))
        newer_snapshot, files = fixture("1.1.1", snapshot=True)
        service = updates.UpdateService(Transport([newer_snapshot], files))
        self.assertIsNone(service.check("1.0.1", platform="windows", channel="release", consent=True))
        self.assertIsNone(service.check("1.1.1", platform="windows", channel="snapshot", consent=True))
        self.assertEqual(service.check("1.0.1", platform="windows", channel="snapshot",
                                       consent=True).tag, "Snapshot-v1.1.1")

    # OpenAI-Codex_SourceCode02: published Windows assets are not an upgrade.
    def test_snapshot_110_windows_is_unavailable_but_linux_still_verifies(self):
        for platform, kinds in (("windows", ("setup", "msi")), ("linux", ("deb", "tar"))):
            for title in ("Snapshot v1.1.0", "Snapshot Version 1.1.0"):
                for kind in kinds:
                    with self.subTest(platform=platform, title=title, kind=kind):
                        service, transport, launcher, release = self.service(platform, snapshot=True, version="1.1.0")
                        release["name"] = title
                        release["id"] = 501109956
                        result = service.check_result(
                            "1.0.1", platform=platform, channel="snapshot", kind=kind, consent=True,
                        )
                        if platform == "windows":
                            self.assertEqual(result, updates.UpdateCheckResult(None, True))
                            self.assertIsNone(service._offer)
                            self.assertEqual(transport.calls, [updates.RELEASES_API])
                        else:
                            self.assertEqual((result.offer.tag, result.offer.kind), ("Snapshot-v1.1.0", kind))
                            self.assertEqual(transport.calls, [
                                updates.RELEASES_API,
                                "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/"
                                "Snapshot-v1.1.0/SHA256SUMS-linux-x86_64.txt",
                            ])
                        launcher.assert_not_called()

    def test_snapshot_110_windows_does_not_fall_back_or_accept_a_bound_offer(self):
        blocked, files = fixture("1.1.0", snapshot=True)
        blocked["id"] = 501109956
        older, older_files = fixture("1.0.2", snapshot=True)
        blocked["assets"].append({
            "name": "ShadowPlayer_1.1.0_upgrade.exe",
            "browser_download_url": "https://example.test/upgrade",
        })
        transport = Transport([older, blocked], files | older_files)
        launcher = Mock()
        service = updates.UpdateService(transport, launcher)
        result = service.check_result("1.0.1", platform="windows", channel="snapshot", consent=True)
        self.assertEqual(result, updates.UpdateCheckResult(None, True))
        self.assertEqual(transport.calls, [updates.RELEASES_API])
        asset = blocked["assets"][0]
        offer = updates.Offer("Snapshot-v1.1.0", "1.1.0", "snapshot", "windows", "setup",
                              asset["name"], asset["size"], sha(files[asset["browser_download_url"]]),
                              asset["browser_download_url"])
        service._offer = offer
        with self.assertRaises(updates.UpdateError):
            service.download(offer, Path("."), consent=True)
        verified = updates.Verified(offer, Path(offer.name))
        service._verified = verified
        with self.assertRaises(updates.UpdateError):
            service.install(verified, consent=True)
        self.assertEqual(transport.calls, [updates.RELEASES_API])
        launcher.assert_not_called()
    # OpenAI-Codex_SourceCode02: the next candidate remains a full upgrade.
    def test_snapshot_111_upgrade_titles_and_version_boundaries(self):
        for platform, kinds in (("windows", ("setup", "msi")), ("linux", ("deb", "tar"))):
            for title in ("Snapshot v1.1.1", "Snapshot Version 1.1.1", "ShadowPlayer Snapshot v1.1.1"):
                for kind in kinds:
                    with self.subTest(platform=platform, title=title, kind=kind):
                        release, files = fixture("1.1.1", platform=platform, snapshot=True)
                        release["name"] = title
                        transport = Transport([release], files)
                        service = updates.UpdateService(transport, Mock())
                        offer = service.check("Snapshot-v1.1.0", platform=platform, channel="snapshot",
                                              kind=kind, consent=True)
                        self.assertEqual((offer.tag, offer.version, offer.kind),
                                         ("Snapshot-v1.1.1", "1.1.1", kind))
                        self.assertEqual(len(transport.calls), 2)
                        for installed in ("Snapshot-v1.1.1", "Snapshot-v1.1.2"):
                            transport.calls.clear()
                            self.assertIsNone(service.check(installed, platform=platform, channel="snapshot",
                                                            kind=kind, consent=True))
                            self.assertEqual(transport.calls, [updates.RELEASES_API])
                        self.assertIsNone(service.check("1.1.0", platform=platform, channel="release",
                                                        kind=kind, consent=True))

    def test_snapshot_110_title_does_not_allow_other_metadata_or_versions(self):
        for version, snapshot, change, installed, channel in (
            ("1.1.0", True, {"name": "Snapshot version 1.1.0"}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"name": "Snapshot Verison 1.1.0"}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"name": "Snapshot Version 1.1.0 "}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"name": "Snapshot Version 1.1.1"}, "1.0.1", "snapshot"),
            ("1.1.1", True, {"name": "Snapshot Version 1.1.2"}, "1.0.1", "snapshot"),
            ("1.1.1", True, {"name": "Snapshot Verison 1.1.1"}, "1.0.1", "snapshot"),
            ("1.1.0", False, {}, "1.0.1", "release"),
            ("1.1.0", True, {"tag_name": "snapshot-v1.1.0"}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"tag_name": "Snapshot-V1.1.0"}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"tag_name": "Snapshot-v1.1.00"}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"prerelease": True}, "1.0.1", "snapshot"),
            ("1.1.0", True, {"draft": True}, "1.0.1", "snapshot"),
            ("1.1.0", True, {}, "1.0.1", "release"),
            ("1.1.0", True, {}, "1.1.0", "snapshot"),
            ("1.1.0", True, {}, "1.1.1", "snapshot"),
        ):
            with self.subTest(version=version, snapshot=snapshot, change=change, installed=installed,
                              channel=channel):
                release, files = fixture(version, platform="linux", snapshot=snapshot)
                release["name"] = "Snapshot Version 1.1.0"
                release.update(change)
                transport = Transport([release], files)
                service = updates.UpdateService(transport)
                self.assertIsNone(service.check(installed, platform="linux", channel=channel, consent=True))
                self.assertEqual(transport.calls, [updates.RELEASES_API])

    # OpenAI-Codex_SourceCode02: pin public identity without disabling the private candidate.
    def test_public_snapshot_identity_or_any_windows_digest_blocks_upgrade(self):
        assets = (
            ("ShadowPlayer_1.1.0_x64-setup.exe", 28777528,
             "36d4ef2cc40eefc25857ba4d3e9e766bce9d10028e237127c135195718f9439a"),
            ("ShadowPlayer_1.1.0_x64_en-US.msi", 28753920,
             "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9"),
            ("SHA256SUMS.txt", 198,
             "90bbec8edd220fe650d137b0faac8214bd05f6bbfe762596670dc1e4a5e5a17c"),
        )
        for title in ("Snapshot v1.1.0", "Snapshot Version 1.1.0"):
            for name, size, digest in assets:
                with self.subTest(title=title, name=name):
                    release, files = fixture("1.1.0", snapshot=True)
                    release["name"] = title
                    root = "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/"
                    release["assets"] = [{"name": name, "size": size, "digest": "sha256:" + digest,
                                          "browser_download_url": root + name}]
                    transport = Transport([release], files)
                    service = updates.UpdateService(transport)
                    self.assertEqual(service.check_result(
                        "1.0.1", platform="windows", channel="snapshot", consent=True,
                    ), updates.UpdateCheckResult(None, True))
                    self.assertEqual(transport.calls, [updates.RELEASES_API])
                    if name != "SHA256SUMS.txt":
                        offer = updates.Offer("Snapshot-v1.1.0", "1.1.0", "snapshot", "windows",
                                              "setup" if name.endswith(".exe") else "msi",
                                              name, size, digest, root + name)
                        with self.assertRaises(updates.UpdateError):
                            service._validate_offer(offer)
            release, files = fixture("1.1.0", snapshot=True)
            release.update(id=501109956, name=title)
            transport = Transport([release], files)
            self.assertEqual(updates.UpdateService(transport).check_result(
                "1.0.1", platform="windows", channel="snapshot", consent=True,
            ), updates.UpdateCheckResult(None, True))
            self.assertEqual(transport.calls, [updates.RELEASES_API])

    # OpenAI-Codex_SourceCode02: a changed tag cannot authorize a known fresh-only payload.
    def test_known_fresh_windows_hashes_cannot_be_relabelled(self):
        for digest in updates._FRESH_WINDOWS_DIGESTS:
            with self.subTest(digest=digest):
                release, files = fixture("1.1.1", snapshot=True)
                release["assets"][0]["digest"] = "sha256:" + digest
                transport = Transport([release], files)
                service = updates.UpdateService(transport, Mock())
                self.assertEqual(service.check_result(
                    "Snapshot-v1.1.0", platform="windows", channel="snapshot", consent=True,
                ), updates.UpdateCheckResult(None, True))
                self.assertEqual(transport.calls, [updates.RELEASES_API])
                name = "ShadowPlayer_1.1.1_x64-setup.exe"
                offer = updates.Offer("Snapshot-v1.1.1", "1.1.1", "snapshot", "windows", "setup",
                                      name, 1, digest, updates._url("Snapshot-v1.1.1", name))
                service._offer = offer
                with self.assertRaises(updates.UpdateError):
                    service.download(offer, Path("."), consent=True)
                verified = updates.Verified(offer, Path(name))
                service._verified = verified
                with self.assertRaises(updates.UpdateError):
                    service.install(verified, consent=True)
                self.assertEqual(transport.calls, [updates.RELEASES_API])

    # OpenAI-Codex_SourceCode02: the tag blocks Windows even without trustworthy IDs or assets.
    def test_snapshot_110_blocks_windows_without_a_valid_id_or_assets(self):
        for identity in ("missing", None, 0, -1, True, "501109956", {}):
            for assets in ("complete", "empty", "invalid"):
                with self.subTest(identity=identity, assets=assets):
                    release, _ = fixture("1.1.0", snapshot=True)
                    if identity != "missing":
                        release["id"] = identity
                    if assets != "complete":
                        release["assets"] = [] if assets == "empty" else None
                    older, files = fixture("1.0.2", snapshot=True)
                    transport = Transport([older, release], files)
                    launcher = Mock()
                    service = updates.UpdateService(transport, launcher)
                    self.assertEqual(service.check_result(
                        "1.0.1", platform="windows", channel="snapshot", consent=True,
                    ), updates.UpdateCheckResult(None, True))
                    self.assertEqual(transport.calls, [updates.RELEASES_API])
                    self.assertIsNone(service._offer)
                    launcher.assert_not_called()

    def test_stable_110_windows_remains_eligible(self):
        release, files = fixture("1.1.0")
        transport = Transport([release], files)
        offer = updates.UpdateService(transport).check(
            "1.0.1", platform="windows", channel="release", consent=True,
        )
        self.assertEqual((offer.tag, offer.version, offer.channel), ("v1.1.0", "1.1.0", "release"))

    def test_public_linux_fingerprints_do_not_identify_windows_payloads(self):
        assets = [
            {"name": "ShadowPlayer_1.1.0_linux-x86_64.tar.gz", "size": 49760598,
             "digest": "sha256:a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f"},
            {"name": "SHA256SUMS-linux-x86_64.txt", "size": 200,
             "digest": "sha256:017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3"},
        ]
        self.assertFalse(updates._blocked_windows_snapshot(
            "Snapshot-v1.1.0", "linux", release_id=501109956, assets=assets,
        ))
        self.assertFalse(updates._blocked_windows_snapshot(
            "Snapshot-v1.1.1", "windows", assets=assets,
        ))

    def test_private_snapshot_and_linux_keep_their_own_payload_contracts(self):
        release, files = fixture("1.1.0", platform="linux", snapshot=True)
        release["id"] = 501109956
        release["assets"][1].update(
            name="ShadowPlayer_1.1.0_linux-x86_64.tar.gz", size=49760598,
            digest="sha256:a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f",
        )
        self.assertFalse(updates._blocked_windows_snapshot(
            "Snapshot-v1.1.0", "linux", release_id=release["id"], assets=release["assets"],
        ))
        private, files = fixture("1.1.1", snapshot=True)
        transport = Transport([private], files)
        self.assertEqual(updates.UpdateService(transport).check(
            "1.0.1", platform="windows", channel="snapshot", consent=True,
        ).tag, "Snapshot-v1.1.1")
        upgrade = updates.Offer("Snapshot-v1.1.0", "1.1.0", "snapshot", "windows", "setup",
                                "ShadowPlayer_1.1.0_x64-upgrade.exe", 1, "a" * 64,
                                "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/"
                                "Snapshot-v1.1.0/ShadowPlayer_1.1.0_x64-upgrade.exe")
        with self.assertRaises(updates.UpdateError):
            updates.UpdateService(transport)._validate_offer(upgrade)

    def test_snapshot_110_new_title_keeps_source_and_checksum_validation(self):
        for defect in ("source", "checksum"):
            with self.subTest(defect=defect):
                service, transport, _, release = self.service("linux", snapshot=True)
                release["name"] = "Snapshot Version 1.1.0"
                checksum_url = next(url for url in transport.files if url.endswith("/SHA256SUMS-linux-x86_64.txt"))
                if defect == "source":
                    release["assets"][0]["browser_download_url"] = (
                        release["assets"][0]["browser_download_url"].replace("Snapshot-v1.1.0", "v1.1.0")
                    )
                else:
                    transport.files[checksum_url] = b"x" * len(transport.files[checksum_url])
                with self.assertRaises(updates.UpdateError):
                    self.check(service, platform="linux", channel="snapshot")
                expected = [updates.RELEASES_API]
                if defect == "checksum":
                    expected.append(checksum_url)
                self.assertEqual(transport.calls, expected)

    def test_incomplete_platform_assets_return_a_call_local_reason_and_legacy_none(self):
        for platform in ("windows", "linux"):
            for missing in range(3):
                with self.subTest(platform=platform, missing=missing):
                    release, files = fixture(platform=platform)
                    del release["assets"][missing]
                    transport = Transport([release], files)
                    service = updates.UpdateService(transport)
                    options = dict(platform=platform, channel="release", consent=True)
                    unavailable = service.check_result("1.0.1", **options)
                    self.assertIsNone(unavailable.offer)
                    self.assertTrue(unavailable.newer_packages_unavailable)
                    self.assertIsNone(service.check("1.0.1", **options))
                    self.assertEqual(transport.calls, [updates.RELEASES_API] * 2)

                    transport.releases = []
                    self.assertEqual(service.check_result("1.0.1", **options),
                                     updates.UpdateCheckResult(None))
                    self.assertTrue(unavailable.newer_packages_unavailable)
                    self.assertIsNone(service._offer)

    def test_snapshot_111_missing_assets_never_offer_a_download(self):
        # OpenAI-Codex_SourceCode02: incomplete snapshots cannot be downloaded.
        for platform in ("windows", "linux"):
            for missing in range(3):
                with self.subTest(platform=platform, missing=missing):
                    release, files = fixture("1.1.1", platform=platform, snapshot=True)
                    del release["assets"][missing]
                    transport = Transport([release], files)
                    service = updates.UpdateService(transport)
                    result = service.check_result(
                        "1.0.1", platform=platform, channel="snapshot", consent=True,
                    )
                    self.assertIsNone(result.offer)
                    self.assertTrue(result.newer_packages_unavailable)
                    self.assertIsNone(service._offer)
                    self.assertEqual(transport.calls, [updates.RELEASES_API])

    # OpenAI-Codex_SourceCode02: an eligible promotion still needs a local package set.
    def test_same_version_promotion_requires_complete_platform_assets(self):
        for platform, kind, other_platform in (
            ("windows", "setup", "linux"), ("linux", "deb", "windows"),
        ):
            stable, files = fixture(platform=platform)
            foreign, foreign_files = fixture(platform=other_platform)
            older, older_files = fixture("1.0.1", platform=platform)
            same_snapshot, snapshot_files = fixture(platform=platform, snapshot=True)
            installer, companion, checksums = stable["assets"]
            cases = {
                "complete": [installer, companion, checksums],
                "installer missing": [companion, checksums],
                "companion missing": [installer, checksums],
                "checksum file missing": [installer, companion],
                "other platform only": foreign["assets"],
            }
            for case, assets in cases.items():
                with self.subTest(platform=platform, case=case):
                    transport = Transport(
                        [older, same_snapshot, dict(stable, assets=assets)],
                        files | foreign_files | older_files | snapshot_files,
                    )
                    launcher = Mock()
                    service = updates.UpdateService(transport, launcher)
                    result = service.check_result(
                        "Snapshot-v1.1.0", platform=platform, channel="snapshot", consent=True,
                    )
                    if case == "complete":
                        self.assertEqual(result, updates.UpdateCheckResult(updates.Offer(
                            "v1.1.0", "1.1.0", "release", platform, kind, installer["name"],
                            installer["size"], sha(files[installer["browser_download_url"]]),
                            installer["browser_download_url"],
                        )))
                        self.assertEqual(transport.calls, [
                            updates.RELEASES_API, checksums["browser_download_url"],
                        ])
                    else:
                        self.assertEqual(result, updates.UpdateCheckResult(
                            None, newer_packages_unavailable=True,
                        ))
                        self.assertEqual(transport.calls, [updates.RELEASES_API])
                    launcher.assert_not_called()

    def test_missing_assets_do_not_count_for_ineligible_offers(self):
        for version, snapshot, flags, installed, channel in (
            ("1.1.0", False, {"draft": True}, "1.0.1", "release"),
            ("1.1.0", False, {"prerelease": True}, "1.0.1", "release"),
            ("1.1.0", True, {}, "1.0.1", "release"),
            ("1.1.0", True, {}, "1.1.0", "snapshot"),
            ("1.1.0", False, {}, "1.1.0", "release"),
            ("1.1.0", False, {}, "1.1.1", "release"),
        ):
            with self.subTest(version=version, snapshot=snapshot, flags=flags, channel=channel):
                release, _ = fixture(version, snapshot=snapshot)
                release.update(flags, assets=[])
                transport = Transport([release], {})
                service = updates.UpdateService(transport)
                result = service.check_result(installed, platform="windows", channel=channel, consent=True)
                self.assertEqual(result, updates.UpdateCheckResult(None))
                self.assertEqual(transport.calls, [updates.RELEASES_API])

    def test_same_version_promotion_rejects_an_incomplete_checksum_manifest(self):
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                stable, files = fixture(platform=platform)
                installer, _, checksums = stable["assets"]
                installer_name = installer["name"]
                installer_digest = sha(files[installer["browser_download_url"]])
                checksum_url = checksums["browser_download_url"]
                incomplete = f"{installer_digest}  {installer_name}\n".encode("ascii")
                checksums.update(size=len(incomplete), digest="sha256:" + sha(incomplete))
                files[checksum_url] = incomplete
                transport = Transport([stable], files)
                service = updates.UpdateService(transport, Mock())
                with self.assertRaises(updates.UpdateError):
                    service.check_result(
                        "Snapshot-v1.1.0", platform=platform, channel="snapshot", consent=True,
                    )
                self.assertEqual(transport.calls, [updates.RELEASES_API, checksum_url])

    def test_verified_fallback_beats_missing_newer_platform_assets(self):
        newer, _ = fixture("1.1.1", platform="windows")
        fallback, files = fixture("1.1.0", platform="linux")
        transport = Transport([fallback, newer], files)
        service = updates.UpdateService(transport)
        result = service.check_result("1.0.1", platform="linux", channel="release", consent=True)
        self.assertIsNotNone(result.offer)
        self.assertEqual(result.offer.tag, "v1.1.0")
        self.assertIs(result.offer, service._offer)
        self.assertFalse(result.newer_packages_unavailable)
        checksum_url = next(url for url in files if url.endswith("/SHA256SUMS-linux-x86_64.txt"))
        self.assertEqual(transport.calls, [updates.RELEASES_API, checksum_url])

    def test_missing_assets_reason_does_not_escape_cancelled_or_invalid_checks(self):
        newer, _ = fixture("1.1.1", platform="windows")
        invalid, _ = fixture("1.1.0", platform="linux")
        invalid["assets"][0]["digest"] = "unverified"
        transport = Transport([newer], {})
        service = updates.UpdateService(transport)
        options = dict(platform="linux", channel="release", consent=True)
        self.assertTrue(service.check_result("1.0.1", **options).newer_packages_unavailable)

        cancelled = updates.UpdateCancellation()
        cancelled.set()
        with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
            service.check_result("1.0.1", cancel=cancelled, **options)
        self.assertEqual(transport.calls, [updates.RELEASES_API])
        transport.releases.append(invalid)
        with self.assertRaises(updates.UpdateError):
            service.check_result("1.0.1", **options)
        transport.releases = []
        self.assertEqual(service.check_result("1.0.1", **options), updates.UpdateCheckResult(None))

    def test_all_platform_kinds_verify_both_assets_and_sums(self):
        for platform, kinds in (("windows", ("setup", "msi")), ("linux", ("deb", "tar"))):
            for kind in kinds:
                with self.subTest(platform=platform, kind=kind):
                    service, transport, _, release = self.service(platform)
                    offer = self.check(service, platform=platform, kind=kind)
                    self.assertEqual((offer.platform, offer.kind), (platform, kind))
                    self.assertEqual(offer.sha256, sha(transport.files[offer.url]))
                    self.assertEqual(len(transport.calls), 2)
                    release["assets"][0]["digest"] = "sha256:" + "0" * 64
                    with self.assertRaises(updates.UpdateError):
                        self.check(service, platform=platform, kind=kind)

    def test_metadata_rejects_unsafe_or_ambiguous_assets(self):
        for change in ("url", "size", "digest", "duplicate", "sums"):
            with self.subTest(change=change):
                service, transport, _, release = self.service()
                asset = release["assets"][0]
                if change == "url":
                    asset["browser_download_url"] = "https://example.org/file.exe"
                elif change == "size":
                    asset["size"] = True
                elif change == "digest":
                    asset["digest"] = "sha256:bad"
                elif change == "duplicate":
                    release["assets"].append(dict(asset))
                else:
                    sums = release["assets"][-1]
                    url = sums["browser_download_url"]
                    transport.files[url] += b"extra\n"
                with self.assertRaises(updates.UpdateError):
                    self.check(service)
        service, _, _, release = self.service()
        release["draft"] = True
        self.assertIsNone(self.check(service))

    def test_github_asset_digest_hex_is_case_insensitive_and_normalized(self):
        release, files = fixture()
        for index, asset in enumerate(release["assets"]):
            prefix, digest = asset["digest"].split(":", 1)
            asset["digest"] = prefix + ":" + (
                digest.upper() if index % 2 == 0
                else "".join(char.upper() if offset % 2 else char
                             for offset, char in enumerate(digest))
            )
        launcher = Mock()
        service = updates.UpdateService(Transport([release], files), launcher)
        offer = self.check(service)
        self.assertEqual(offer.sha256, sha(files[offer.url]))
        with tempfile.TemporaryDirectory() as folder:
            verified = service.download(offer, folder, consent=True)
            self.assertEqual(verified.path.read_bytes(), files[offer.url])
        launcher.assert_not_called()

    def test_github_asset_digest_prefix_width_and_hex_stay_strict(self):
        for invalid in ("SHA256:" + "A" * 64, "sha256:" + "A" * 63,
                        "sha256:" + "A" * 63 + "G", "sha256:" + "Ａ" * 64):
            with self.subTest(digest=invalid):
                service, transport, _, release = self.service()
                release["assets"][0]["digest"] = invalid
                with self.assertRaises(updates.UpdateError):
                    self.check(service)
                self.assertEqual(transport.calls, [updates.RELEASES_API])

    def test_checksum_rows_and_redirects_are_strict(self):
        digest = "a" * 64
        for data in (f"{digest}  a\n{digest}  a\n", f"{digest}  ../a\n", f"{digest}  a\n"):
            with self.subTest(data=data), self.assertRaises(updates.UpdateError):
                updates._sum_rows(data.encode(), ("a", "b"))
        self.assertTrue(updates._safe_redirect("https://release-assets.githubusercontent.com/file?x=1"))
        for url in ("http://release-assets.githubusercontent.com/file",
                    "https://release-assets.githubusercontent.com.evil.test/file",
                    "https://user@release-assets.githubusercontent.com/file",
                    "https://release-assets.githubusercontent.com:443/file",
                    "https://release-assets.githubusercontent.com/\nfile"):
            with self.subTest(url=url):
                self.assertFalse(updates._safe_redirect(url))

    def test_json_rejects_duplicate_keys_and_nonfinite_values(self):
        for data in (b'{"key": 1, "key": 2}', b'{"value": NaN}', b'\xff'):
            with self.subTest(data=data), self.assertRaises(updates.UpdateError):
                updates._json(data)

    def test_download_install_require_bound_objects_and_separate_consent(self):
        service, transport, launcher, _ = self.service()
        offer = self.check(service)
        with tempfile.TemporaryDirectory() as folder:
            count = len(transport.calls)
            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=False)
            with self.assertRaises(updates.UpdateError):
                service.download(replace(offer), folder, consent=True)
            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=True, cancel=lambda: True)
            self.assertEqual(len(transport.calls), count)
            verified = service.download(offer, folder, consent=True)
            self.assertEqual(verified.path.read_bytes(), transport.files[offer.url])
            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=True)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=False)
            with self.assertRaises(updates.UpdateError):
                service.install(replace(verified), consent=True)
            launcher.assert_not_called()
            service.install(verified, consent=True)
            launcher.assert_called_once_with(verified.path, offer)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)

    def test_corrupt_or_cancelled_download_and_changed_file_never_launch(self):
        service, transport, launcher, _ = self.service()
        offer = self.check(service)
        original = transport.files[offer.url]
        with tempfile.TemporaryDirectory() as folder:
            transport.files[offer.url] = b"x" * len(original)
            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=True)
            self.assertEqual(list(Path(folder).iterdir()), [])
            transport.files[offer.url] = original
            verified = service.download(offer, folder, consent=True)
            verified.path.write_bytes(b"x" * len(original))
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)
            launcher.assert_not_called()

    @staticmethod
    def native_response(data):
        # OpenAI-Codex_SourceCode02: parse a synthetic HTTP response without a socket.
        wire = f"HTTP/1.1 200 OK\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data
        sock = SimpleNamespace(makefile=lambda _mode: io.BytesIO(wire))
        response = HTTPResponse(sock)
        response.begin()
        return response

    def test_native_fragmented_responses_cancel_before_collecting_or_writing(self):
        # OpenAI-Codex_SourceCode02: cancel inside read1, before its chunk is accepted.
        for phase in ("metadata", "download"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder:
                release, files = fixture()
                launcher = Mock()
                service = updates.UpdateService(Transport([release], files), launcher)
                offer = self.check(service) if phase == "download" else None
                service.transport = updates.HttpTransport()
                cancel = updates.UpdateCancellation()
                calls, responses = [], []
                writes = Mock()
                real_fdopen = os.fdopen

                @contextmanager
                def track_output(*args, **kwargs):
                    with real_fdopen(*args, **kwargs) as output:
                        yield SimpleNamespace(fileno=output.fileno, write=writes)

                def open_response(url):
                    calls.append(url)
                    data = json.dumps([release]).encode() if url == updates.RELEASES_API else files[url]
                    response = self.native_response(data)
                    read1 = response.read1

                    def cancel_after_read(size):
                        chunk = read1(min(size, 3))
                        cancel.set()
                        return chunk

                    response.read1 = Mock(side_effect=cancel_after_read)
                    response.read = Mock(side_effect=AssertionError("Native read1 was bypassed"))
                    responses.append(response)
                    return response

                with patch.object(updates.HttpTransport, "open", side_effect=open_response), \
                        patch.object(updates.os, "fdopen", side_effect=track_output):
                    with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                        if phase == "metadata":
                            self.check(service, cancel=cancel)
                        else:
                            service.download(offer, folder, consent=True, cancel=cancel)
                self.assertEqual(calls, [updates.RELEASES_API if phase == "metadata" else offer.url])
                self.assertEqual(len(responses), 1)
                responses[0].read1.assert_called_once()
                responses[0].read.assert_not_called()
                self.assertTrue(responses[0].closed)
                writes.assert_not_called()
                self.assertEqual(list(Path(folder).iterdir()), [])
                self.assertIsNone(service._verified)
                if phase == "metadata":
                    self.assertIsNone(service._offer)
                launcher.assert_not_called()

    def test_native_fragmented_responses_complete_and_verify(self):
        # OpenAI-Codex_SourceCode02: bounded fragments still produce the exact verified file.
        release, files = fixture()
        launcher = Mock()
        service = updates.UpdateService(updates.HttpTransport(), launcher)
        calls, responses = [], []

        def open_response(url):
            calls.append(url)
            data = json.dumps([release]).encode() if url == updates.RELEASES_API else files[url]
            response = self.native_response(data)
            read1 = response.read1
            response.read1 = Mock(side_effect=lambda size: read1(min(size, 3)))
            response.read = Mock(side_effect=AssertionError("Native read1 was bypassed"))
            responses.append(response)
            return response

        with tempfile.TemporaryDirectory() as folder, \
                patch.object(updates.HttpTransport, "open", side_effect=open_response):
            offer = self.check(service)
            verified = service.download(offer, folder, consent=True)
            self.assertEqual(verified.path.read_bytes(), files[offer.url])
            self.assertEqual(sha(verified.path.read_bytes()), offer.sha256)
            self.assertEqual(calls[0], updates.RELEASES_API)
            self.assertEqual(calls[-1], offer.url)
            self.assertEqual(len(calls), 3)
        for response in responses:
            self.assertGreater(response.read1.call_count, 1)
            response.read.assert_not_called()
            self.assertTrue(response.closed)
        launcher.assert_not_called()

    def test_response_reader_preserves_custom_read_and_missing_read1(self):
        # OpenAI-Codex_SourceCode02: inherited BytesIO.read1 must not bypass an overridden read.
        reads = []

        class CustomStream(io.BytesIO):
            def read(self, size=-1):
                reads.append(size)
                return super().read(min(size, 2))

        custom = CustomStream(b"abcdef")
        transport = SimpleNamespace(open=lambda _url: custom)
        self.assertEqual(updates._read(transport, updates.RELEASES_API, 6, lambda: False), b"abcdef")
        self.assertGreater(len(reads), 1)
        self.assertTrue(custom.closed)

        native = self.native_response(b"abcdef")
        native.read1 = None
        with patch.object(updates.HttpTransport, "open", return_value=native):
            self.assertEqual(updates._read(updates.HttpTransport(), updates.RELEASES_API, 6,
                                           lambda: False), b"abcdef")
        self.assertTrue(native.closed)

    def test_cancel_during_download_and_existing_file_are_preserved(self):
        service, transport, launcher, _ = self.service()
        offer = self.check(service)
        with tempfile.TemporaryDirectory() as folder:
            calls = []

            def cancel():
                calls.append(None)
                return len(calls) >= 3

            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=True, cancel=cancel)
            self.assertEqual(list(Path(folder).iterdir()), [])
            destination = Path(folder) / offer.name
            destination.write_bytes(b"existing synthetic file")
            count = len(transport.calls)
            with self.assertRaises(updates.UpdateError):
                service.download(offer, folder, consent=True)
            self.assertEqual(destination.read_bytes(), b"existing synthetic file")
            self.assertEqual(len(transport.calls), count)
            launcher.assert_not_called()

    def test_installer_connection_failure_cleans_staging_and_preserves_an_existing_file(self):
        for platform in ("windows", "linux"):
            for boundary in ("open", "read"):
                with self.subTest(platform=platform, boundary=boundary):
                    service, transport, launcher, _ = self.service(platform=platform)
                    offer = self.check(service, platform=platform)
                    with tempfile.TemporaryDirectory() as folder:
                        directory = Path(folder)
                        with self.fail_request(transport, offer.url, boundary=boundary,
                                               error=URLError(TimeoutError("private endpoint sample"))):
                            with self.assertRaises(updates.UpdateConnectionError) as raised:
                                service.download(offer, directory, consent=True)
                            self.assertEqual(str(raised.exception), "The update connection failed or timed out.")
                            self.assertEqual(transport.calls.count(offer.url), 1)
                            self.assertIsNone(service._verified)
                            self.assertEqual(list(directory.iterdir()), [])
                            destination = directory / offer.name
                            destination.write_bytes(b"existing synthetic file")
                            with self.assertRaisesRegex(updates.UpdateError, "destination already exists"):
                                service.download(offer, directory, consent=True)
                            self.assertEqual(destination.read_bytes(), b"existing synthetic file")
                            self.assertEqual(transport.calls.count(offer.url), 1)
                    launcher.assert_not_called()

    def test_revocation_wins_when_an_admitted_network_call_fails(self):
        for download in (False, True):
            for boundary in ("open", "read"):
                with self.subTest(download=download, boundary=boundary):
                    service, transport, launcher, _ = self.service()
                    cancellation = updates.UpdateCancellation()
                    directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
                    if download:
                        offer = self.check(service)
                        url = offer.url
                    else:
                        url = updates.RELEASES_API
                    with self.fail_request(transport, url, boundary=boundary,
                                           error=ConnectionError("private endpoint sample"),
                                           before_error=cancellation.set):
                        with self.assertRaises(updates.UpdateError) as raised:
                            if download:
                                service.download(offer, directory, consent=True, cancel=cancellation)
                            else:
                                self.check(service, cancel=cancellation)
                    self.assertIs(type(raised.exception), updates.UpdateError)
                    self.assertEqual(str(raised.exception), "Update cancelled.")
                    self.assertEqual(transport.calls.count(url), 1)
                    self.assertIsNone(service._verified)
                    self.assertEqual(list(directory.iterdir()), [])
                    launcher.assert_not_called()

    def test_local_write_timeout_keeps_the_download_verification_failure(self):
        service, transport, launcher, _ = self.service()
        offer = self.check(service)
        fdopen = os.fdopen

        @contextmanager
        def fail_write(fd, mode):
            with fdopen(fd, mode) as output:
                yield SimpleNamespace(
                    fileno=output.fileno, write=Mock(side_effect=TimeoutError("private destination")),
                )

        with tempfile.TemporaryDirectory() as folder, patch.object(updates.os, "fdopen", side_effect=fail_write):
            with self.assertRaises(updates.UpdateError) as raised:
                service.download(offer, folder, consent=True)
            self.assertIs(type(raised.exception), updates.UpdateError)
            self.assertEqual(str(raised.exception), "Download could not be verified.")
            self.assertEqual(transport.calls.count(offer.url), 1)
            self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertIsNone(service._verified)
        launcher.assert_not_called()

    def test_failed_part_verification_never_publishes(self):
        service, _, launcher, _ = self.service()
        offer = self.check(service)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(updates, "_verify_file", side_effect=updates.UpdateError("synthetic")):
                with self.assertRaises(updates.UpdateError):
                    service.download(offer, folder, consent=True)
            self.assertEqual(list(Path(folder).iterdir()), [])
            launcher.assert_not_called()

    def test_revocation_at_transport_boundary_blocks_check_and_checksum(self):
        release, files = fixture()
        for completed, expected in ((0, []), (1, [updates.RELEASES_API])):
            with self.subTest(completed=completed):
                cancellation = updates.UpdateCancellation()

                class TransportRevokedAtBinding(Transport):
                    @property
                    def open(self):
                        if len(self.calls) == completed:
                            cancellation.set()
                        return super().open

                transport = TransportRevokedAtBinding([release], files)
                launcher = Mock()
                service = updates.UpdateService(transport, launcher)
                with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                    self.check(service, cancel=cancellation)
                self.assertEqual(transport.calls, expected)
                self.assertIsNone(service._offer)
                launcher.assert_not_called()

    def test_revocation_at_transport_boundary_blocks_installer_download(self):
        release, files = fixture()
        cancellation = updates.UpdateCancellation()

        class TransportRevokedAtBinding(Transport):
            @property
            def open(self):
                if len(self.calls) == 2:
                    cancellation.set()
                return super().open

        transport = TransportRevokedAtBinding([release], files)
        launcher = Mock()
        service = updates.UpdateService(transport, launcher)
        offer = self.check(service, cancel=cancellation)
        before_download = tuple(transport.calls)
        self.assertEqual(len(before_download), 2)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                service.download(offer, folder, consent=True, cancel=cancellation)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(tuple(transport.calls), before_download)
        self.assertIsNone(service._verified)
        launcher.assert_not_called()

    def test_revocation_during_native_opener_setup_prevents_https_dispatch(self):
        cancellation = updates.UpdateCancellation()
        build_opener = updates.build_opener

        def build_and_revoke(*handlers):
            opener = build_opener(*handlers)
            cancellation.set()
            return opener

        service = updates.UpdateService()
        with patch.object(updates, "build_opener", side_effect=build_and_revoke), \
                patch.object(updates.HTTPSHandler, "https_open") as send:
            with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                self.check(service, cancel=cancellation)
        send.assert_not_called()
        self.assertIsNone(service._offer)

    def test_native_https_redirect_claims_each_checksum_and_download_request(self):
        release, files = fixture()
        sums_url = next(url for url in files if url.endswith("/SHA256SUMS.txt"))
        installer_url = next(url for url in files if url.endswith("-setup.exe"))
        redirect_url = "https://release-assets.githubusercontent.com/synthetic-file"

        for target in (sums_url, installer_url):
            for revoke in (False, True):
                with self.subTest(download=target == installer_url, revoke=revoke):
                    cancellation = updates.UpdateCancellation()
                    requested = []

                    class RedirectBody(io.BytesIO):
                        def read(self, *args):
                            if revoke:
                                # Revocation can take the lock while a response is in flight.
                                self_test.assertTrue(cancellation._lock.acquire(blocking=False))
                                cancellation._lock.release()
                                cancellation.set()
                            return super().read(*args)

                    self_test = self

                    def fake_send(_handler, request):
                        url = request.full_url
                        requested.append(url)
                        headers = Message()
                        if url == target:
                            headers["Location"] = redirect_url
                            response = addinfourl(RedirectBody(b""), headers, url, 302)
                        else:
                            data = (json.dumps([release]).encode() if url == updates.RELEASES_API
                                    else files[target if url == redirect_url else url])
                            response = addinfourl(io.BytesIO(data), headers, url, 200)
                        response.msg = "Synthetic response"
                        return response

                    launcher = Mock()
                    service = updates.UpdateService(launcher=launcher)
                    with patch.object(updates.HTTPSHandler, "https_open", autospec=True,
                                      side_effect=fake_send):
                        if target == sums_url and revoke:
                            with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                                self.check(service, cancel=cancellation)
                        else:
                            offer = self.check(service, cancel=cancellation)
                            self.assertEqual(offer.url, installer_url)
                            if target == installer_url:
                                with tempfile.TemporaryDirectory() as folder:
                                    if revoke:
                                        with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                                            service.download(offer, folder, consent=True, cancel=cancellation)
                                        self.assertEqual(list(Path(folder).iterdir()), [])
                                    else:
                                        verified = service.download(offer, folder, consent=True,
                                                                    cancel=cancellation)
                                        self.assertEqual(verified.path.read_bytes(), files[installer_url])
                    expected = [updates.RELEASES_API, sums_url]
                    if target == installer_url:
                        expected.append(installer_url)
                    if not revoke:
                        expected.append(redirect_url)
                    self.assertEqual(requested, expected)
                    if revoke:
                        self.assertIsNone(service._verified)
                        if target == sums_url:
                            self.assertIsNone(service._offer)
                    launcher.assert_not_called()

    # OpenAI-Codex_SourceCode02: keep the worker parked while cancelling independently.
    def cancel_at_boundary(self, action, cancellation, boundary):
        with ThreadPoolExecutor(max_workers=2) as workers:
            operation = workers.submit(action)
            try:
                self.assertTrue(boundary.entered.wait(10), "The worker did not reach the boundary")
                workers.submit(cancellation.set).result(timeout=5)
                self.assertTrue(cancellation.is_set())
                self.assertFalse(operation.done(), "Cancellation must return while the native call is blocked")
            finally:
                boundary.release.set()
        return operation

    def test_cancellation_does_not_wait_at_the_https_boundary(self):
        release, _files = fixture()
        real_build_opener = updates.build_opener
        for in_flight in (False, True):
            with self.subTest(in_flight=in_flight):
                boundary = BlockingBoundary()
                cancellation = updates.UpdateCancellation()
                launcher = Mock()
                service = updates.UpdateService(launcher=launcher)

                def build_opener(*handlers):
                    if not in_flight:
                        boundary.pause()
                    return real_build_opener(*handlers)

                def send(_handler, request):
                    if in_flight:
                        boundary.pause()
                    body = io.BytesIO(json.dumps([release]).encode())
                    response = addinfourl(body, Message(), request.full_url, 200)
                    response.msg = "Synthetic response"
                    return response

                with patch.object(updates, "build_opener", side_effect=build_opener), \
                        patch.object(updates.HTTPSHandler, "https_open", autospec=True, side_effect=send) as dispatch:
                    action = lambda: self.check(service, cancel=cancellation)
                    result = self.cancel_at_boundary(action, cancellation, boundary)
                    with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                        result.result()
                    self.assertEqual(dispatch.call_count, int(in_flight))
                    if in_flight:
                        self.assertEqual(dispatch.call_args.args[1].full_url, updates.RELEASES_API)
                self.assertIsNone(service._offer)
                launcher.assert_not_called()

    def test_cancellation_during_final_destination_check_prevents_publication(self):
        service, _, launcher, _ = self.service()
        offer = self.check(service)
        cancellation = updates.UpdateCancellation()
        boundary = BlockingBoundary()
        real_lexists = os.path.lexists
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder).resolve(strict=True)
            expected = destination / offer.name
            destination_checks = []

            def lexists(path):
                if Path(path) == expected:
                    destination_checks.append(path)
                    if len(destination_checks) == 2:
                        boundary.pause()
                return real_lexists(path)

            with patch.object(updates.os.path, "lexists", side_effect=lexists), \
                    patch.object(updates.os, "link") as publish:
                action = lambda: service.download(offer, destination, consent=True, cancel=cancellation)
                result = self.cancel_at_boundary(action, cancellation, boundary)
                with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                    result.result()
                publish.assert_not_called()
            self.assertEqual(len(destination_checks), 2)
            self.assertEqual(list(destination.iterdir()), [])
        self.assertIsNone(service._verified)
        launcher.assert_not_called()

    def test_native_handoff_cancellation_does_not_wait_or_reopen_an_admitted_process(self):
        for in_flight in (False, True):
            with self.subTest(in_flight=in_flight), tempfile.TemporaryDirectory() as folder:
                release, files = fixture()
                service = updates.UpdateService(Transport([release], files))
                offer = self.check(service, kind="setup")
                cancellation = updates.UpdateCancellation()
                boundary = BlockingBoundary()
                process = Mock()

                @contextmanager
                def protect(path, checked_offer, cancel, private_directory):
                    self.assertIs(checked_offer, offer)
                    self.assertIs(cancel, cancellation)
                    self.assertEqual(private_directory[0], path.parent)

                    def recheck():
                        if not in_flight:
                            boundary.pause()

                    yield path, recheck

                def start(_argv, **_options):
                    boundary.pause()
                    return process

                destination = Path(folder).resolve(strict=True)
                with patch.object(updates, "os", Mock(wraps=os)) as host_os, \
                        patch.object(updates, "_private_windows_installer", side_effect=protect), \
                        patch.object(updates.subprocess, "Popen", side_effect=start) as launch:
                    host_os.name = "nt"
                    verified = service.download(offer, destination, consent=True, cancel=cancellation)
                    action = lambda: service.install(verified, consent=True, cancel=cancellation)
                    result = self.cancel_at_boundary(action, cancellation, boundary)

                    if in_flight:
                        self.assertIs(result.result(), process)
                        self.assertIsNone(service._verified)
                        with self.assertRaises(updates.UpdateError):
                            service.install(verified, consent=True, cancel=updates.UpdateCancellation())
                        launch.assert_called_once_with(
                            [str(verified.path)], shell=False, close_fds=True,
                        )
                    else:
                        with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                            result.result()
                        self.assertIs(service._verified, verified)
                        launch.assert_not_called()
                    self.assertEqual(verified.path.read_bytes(), files[offer.url])
                    process.wait.assert_not_called()

    def test_verified_handoff_is_claimed_once_across_cancellation_tokens(self):
        service, _, launcher, _ = self.service()
        offer = self.check(service)
        both_verified = Barrier(2)
        real_verify = updates._verify_file
        with tempfile.TemporaryDirectory() as folder:
            verified = service.download(offer, folder, consent=True)

            def verify(path, checked_offer, cancel):
                real_verify(path, checked_offer, cancel)
                both_verified.wait(timeout=10)

            def launch():
                return service.install(verified, consent=True, cancel=updates.UpdateCancellation())

            with patch.object(updates, "_verify_file", side_effect=verify), \
                    ThreadPoolExecutor(max_workers=2) as workers:
                attempts = [workers.submit(launch) for _ in range(2)]
                outcomes = []
                for attempt in attempts:
                    try:
                        outcomes.append(attempt.result(timeout=15))
                    except updates.UpdateError:
                        outcomes.append(None)
            self.assertEqual(outcomes.count(launcher.return_value), 1)
            self.assertEqual(outcomes.count(None), 1)
            launcher.assert_called_once_with(verified.path, offer)

    def test_revocation_before_check_never_opens_transport(self):
        service, transport, launcher, _ = self.service()
        cancellation = updates.UpdateCancellation()
        cancellation.set()
        with self.assertRaises(updates.UpdateError):
            self.check(service, cancel=cancellation)
        self.assertEqual(transport.calls, [])
        self.assertIsNone(service._offer)
        launcher.assert_not_called()

    def test_revocation_at_publication_does_not_create_destination(self):
        service, _, launcher, _ = self.service()
        offer = self.check(service)
        cancellation = updates.UpdateCancellation()
        regular_path = updates._regular_path
        with tempfile.TemporaryDirectory() as folder:
            directory_checks = []

            def revoke_on_final_directory_check(path):
                result = regular_path(path)
                if Path(path) == Path(folder):
                    directory_checks.append(path)
                    if len(directory_checks) == 2:
                        cancellation.set()
                return result

            with patch.object(updates, "_regular_path", side_effect=revoke_on_final_directory_check), \
                    patch.object(updates.os, "link") as link:
                with self.assertRaises(updates.UpdateError):
                    service.download(offer, folder, consent=True, cancel=cancellation)
            self.assertEqual(len(directory_checks), 2)
            link.assert_not_called()
            self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertIsNone(service._verified)
            launcher.assert_not_called()

    def test_revocation_after_reverification_never_launches(self):
        service, _, launcher, _ = self.service()
        offer = self.check(service)
        cancellation = updates.UpdateCancellation()
        verify_file = updates._verify_file
        with tempfile.TemporaryDirectory() as folder:
            verified = service.download(offer, folder, consent=True)

            def revoke_after_verification(path, checked_offer, cancel):
                verify_file(path, checked_offer, cancel)
                cancellation.set()

            with patch.object(updates, "_verify_file", side_effect=revoke_after_verification):
                with self.assertRaises(updates.UpdateError):
                    service.install(verified, consent=True, cancel=cancellation)
            launcher.assert_not_called()
            self.assertEqual(sha(verified.path.read_bytes()), offer.sha256)

    @contextmanager
    def _windows_stat_views(self, target, host_os):
        """Simulate the metadata fields Windows reports for a handle and a path."""
        real_lstat = Path.lstat
        real_fstat = os.fstat
        initial = real_lstat(target)
        default_birthtime = getattr(initial, "st_birthtime_ns", initial.st_ctime_ns)
        handle_overrides, path_overrides = {}, {}

        def view(info, overrides):
            fields = {
                name: getattr(info, name) for name in (
                    "st_mode", "st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns",
                )
            }
            fields["st_file_attributes"] = getattr(info, "st_file_attributes", 0)
            fields["st_birthtime_ns"] = getattr(info, "st_birthtime_ns", default_birthtime)
            fields.update(overrides)
            return SimpleNamespace(**fields)

        def lstat(path):
            original = real_lstat(path)
            return view(original, path_overrides) if path == target else original

        with patch.object(Path, "lstat", lstat), \
                patch.object(host_os, "fstat", side_effect=lambda fd: view(real_fstat(fd), handle_overrides)):
            yield handle_overrides, path_overrides

    def test_windows_setup_download_publishes_one_private_file_and_locks_it_at_handoff(self):
        release, files = fixture()
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, kind="setup")
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder).resolve(strict=True)
            pinned = []

            def pin(path, leases, *, directory):
                pinned.append(path)
                leases.callback(pinned.remove, path)
                return None if directory else leases.enter_context(path.open("rb"))

            child = Mock()
            with patch.object(updates, "os", Mock(wraps=os)) as host_os:
                host_os.name = "nt"
                verified = service.download(offer, destination, consent=True)
                self.assertEqual(verified.path.parent.parent, destination)
                self.assertTrue(verified.path.parent.name.startswith(".shadowplayer-update-"))

                def observe_launch(argv, *, shell, close_fds):
                    self.assertFalse(shell)
                    self.assertTrue(close_fds)
                    self.assertEqual(argv, [str(verified.path)])
                    self.assertIn(verified.path, pinned)
                    self.assertIn(verified.path.parent, pinned)
                    self.assertEqual(verified.path.read_bytes(), files[offer.url])
                    self.assertEqual(list(destination.rglob("*" + offer.name)), [verified.path])
                    return child

                metadata = (nullcontext() if sys.platform == "win32"
                            else self._windows_stat_views(verified.path, host_os))
                with metadata, patch.object(updates, "_windows_path_locker", return_value=pin), \
                        patch.object(updates.subprocess, "Popen", side_effect=observe_launch) as launch:
                    self.assertIs(service.install(verified, consent=True), child)
                launch.assert_called_once()
            self.assertIsNone(service._verified)
            self.assertEqual(list(verified.path.parent.iterdir()), [verified.path])
            self.assertEqual(pinned, [])
            child.wait.assert_not_called()

    def test_windows_installer_checks_identity_and_each_views_change_time(self):
        # OpenAI-Codex_SourceCode02
        release, files = fixture()
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, kind="setup")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve(strict=True) / offer.name
            path.write_bytes(files[offer.url])
            original_info = path.lstat()
            with path.open("rb") as stream, patch.object(updates, "os", Mock(wraps=os)) as host_os, \
                    self._windows_stat_views(path, host_os) as (handle, name):
                handle["st_ctime_ns"] = 30
                name["st_ctime_ns"] = 20
                recheck = updates._verify_open_installer(stream, path, offer, lambda: False, windows_views=True)
                recheck()

                changes = (
                    (handle, "st_ctime_ns", 31),
                    (name, "st_ctime_ns", 21),
                    (name, "st_ino", original_info.st_ino + 1),
                    (name, "st_nlink", 2),
                    (name, "st_size", offer.size + 1),
                    (name, "st_mtime_ns", original_info.st_mtime_ns + 1),
                    (name, "st_birthtime_ns", -1),
                )
                for metadata, field, value in changes:
                    with self.subTest(field=field, handle=metadata is handle), \
                            patch.dict(metadata, {field: value}), self.assertRaises(updates.UpdateError):
                        recheck()
                recheck()

                stream.seek(0)
                with patch.dict(name, {"st_ino": original_info.st_ino + 1}), \
                        self.assertRaises(updates.UpdateError):
                    updates._verify_open_installer(stream, path, offer, lambda: False, windows_views=True)

    def test_windows_setup_does_not_launch_a_replacement_private_directory(self):
        release, files = fixture()
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, kind="setup")
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder).resolve(strict=True)
            with patch.object(updates, "os", Mock(wraps=os)) as host_os:
                host_os.name = "nt"
                verified = service.download(offer, destination, consent=True)
                retained = verified.path.parent.rename(destination / "retained")
                verified.path.parent.mkdir(mode=0o700)
                verified.path.write_bytes(files[offer.url])
                with patch.object(updates, "_windows_path_locker") as lock, \
                        patch.object(updates.subprocess, "Popen") as launch:
                    with self.assertRaisesRegex(updates.UpdateError, "Open the verified download manually"):
                        service.install(verified, consent=True)
                lock.assert_not_called()
                launch.assert_not_called()
            self.assertEqual((retained / offer.name).read_bytes(), files[offer.url])

    def test_windows_setup_cancel_removes_its_private_download_and_never_overwrites(self):
        release, files = fixture()
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, kind="setup")
        cancellation = updates.UpdateCancellation()
        verify_file = updates._verify_file

        def revoke_after_verification(path, checked_offer, cancel):
            verify_file(path, checked_offer, cancel)
            cancellation.set()

        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder).resolve(strict=True)
            with patch.object(updates, "os", Mock(wraps=os)) as host_os:
                host_os.name = "nt"
                with patch.object(updates, "_verify_file", side_effect=revoke_after_verification):
                    with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                        service.download(offer, destination, consent=True, cancel=cancellation)
                self.assertEqual(list(destination.iterdir()), [])
                existing = destination / offer.name
                existing.write_bytes(b"existing download")
                with self.assertRaisesRegex(updates.UpdateError, "destination already exists"):
                    service.download(offer, destination, consent=True)
                self.assertEqual(list(destination.iterdir()), [existing])
                self.assertEqual(existing.read_bytes(), b"existing download")
            self.assertIsNone(service._verified)

    def test_windows_msi_remains_a_verified_manual_install_with_no_process_wait(self):
        release, files = fixture()
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, kind="msi")
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder).resolve(strict=True)
            with patch.object(updates, "os", Mock(wraps=os)) as host_os, \
                    patch.object(updates.subprocess, "Popen") as launch:
                host_os.name = "nt"
                verified = service.download(offer, destination, consent=True)
                with self.assertRaisesRegex(updates.UpdateError, "Open the verified download manually"):
                    service.install(verified, consent=True)
            launch.assert_not_called()
            self.assertIs(service._verified, verified)
            self.assertEqual(list(destination.iterdir()), [verified.path])
            self.assertEqual(verified.path.read_bytes(), files[offer.url])

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX ownership is native.")
    @patch.object(updates, "_linux_deb_opener_available", return_value=True)
    def test_linux_deb_handoff_accepts_only_a_private_verified_regular_file(self, _opener):
        for change in (None, "ordinary", "directory", "file", "hardlink", "redirect", "bytes"):
            with self.subTest(change=change):
                # A shared /tmp ancestor intentionally fails the product protection check.
                with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder:
                    release, files = fixture(platform="linux")
                    service = updates.UpdateService(Transport([release], files))
                    offer = self.check(service, platform="linux")
                    destination = Path(folder)
                    if change == "ordinary":
                        destination.chmod(0o755)
                    verified = service.download(offer, destination, consent=True)
                    self.assertFalse(verified.manual_install_only)
                    if change == "ordinary":
                        self.assertEqual(verified.path.parent.parent, destination)
                        self.assertEqual(list(destination.iterdir()), [verified.path.parent])
                        self.assertEqual(stat.S_IMODE(verified.path.parent.stat().st_mode), 0o700)
                        self.assertEqual(list(verified.path.parent.iterdir()), [verified.path])
                    elif change == "directory":
                        destination.chmod(0o750)
                    elif change == "file":
                        verified.path.chmod(0o640)
                    elif change == "hardlink":
                        os.link(verified.path, destination / "alias")
                    elif change == "redirect":
                        original = verified.path.rename(destination / "original")
                        verified.path.symlink_to(original.name)
                    elif change == "bytes":
                        verified.path.write_bytes(b"x" * offer.size)
                    with patch.object(updates.subprocess, "Popen") as launch:
                        if change in (None, "ordinary"):
                            self.assertIs(service.install(verified, consent=True), launch.return_value)
                            launch.assert_called_once_with(
                                ["/usr/bin/xdg-open", str(verified.path)], shell=False, close_fds=True,
                            )
                        else:
                            with self.assertRaises(updates.UpdateError):
                                service.install(verified, consent=True)
                            launch.assert_not_called()
                            self.assertTrue(verified.path.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX ownership is native.")
    def test_linux_deb_missing_opener_keeps_the_verified_download_for_manual_install(self):
        release, files = fixture(platform="linux")
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, platform="linux", kind="deb")
        with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder, \
                patch.object(updates, "_linux_deb_opener_available", return_value=False) as opener, \
                patch.object(updates.subprocess, "Popen") as launch:
            destination = Path(folder)
            verified = service.download(offer, destination, consent=True)
            self.assertTrue(verified.manual_install_only)
            self.assertIsNotNone(service._linux_download_identity)
            self.assertEqual(verified.path, destination / offer.name)
            self.assertEqual(sha(verified.path.read_bytes()), offer.sha256)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)
            opener.assert_called_once_with()
            launch.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dispatch selects the DEB handoff.")
    def test_linux_deb_opener_is_checked_again_before_the_native_handoff(self):
        release, files = fixture(platform="linux")
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, platform="linux", kind="deb")
        with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder, \
                patch.object(updates, "_linux_deb_opener_available", side_effect=(True, False)) as opener, \
                patch.object(updates.subprocess, "Popen") as launch:
            verified = service.download(offer, Path(folder), consent=True)
            self.assertFalse(verified.manual_install_only)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=False)
            opener.assert_called_once_with()
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)
            self.assertEqual(opener.call_count, 2)
            self.assertIs(service._verified, verified)
            self.assertEqual(verified.path.read_bytes(), files[offer.url])
            launch.assert_not_called()

    def test_linux_tar_and_injected_deb_launcher_do_not_check_the_native_opener(self):
        release, files = fixture(platform="linux")
        launcher = Mock()
        for kind, selected_launcher in (("tar", updates.launch_installer), ("deb", launcher)):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder, \
                    patch.object(updates, "_linux_deb_opener_available") as opener, \
                    patch.object(updates.subprocess, "Popen") as native_launch:
                service = updates.UpdateService(Transport([release], files), selected_launcher)
                offer = self.check(service, platform="linux", kind=kind)
                verified = service.download(offer, Path(folder).resolve(strict=True), consent=True)
                self.assertFalse(verified.manual_install_only)
                result = service.install(verified, consent=True)
                if kind == "tar":
                    self.assertIsNone(result)
                    launcher.assert_not_called()
                else:
                    self.assertIs(result, launcher.return_value)
                    launcher.assert_called_once_with(verified.path, offer)
                opener.assert_not_called()
                native_launch.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX ownership is native.")
    def test_linux_deb_cancel_cleans_the_private_subdirectory_and_shared_paths_stay_manual(self):
        release, files = fixture(platform="linux")
        service = updates.UpdateService(Transport([release], files))
        offer = self.check(service, platform="linux")
        cancellation = updates.UpdateCancellation()
        verify_file = updates._verify_file

        def revoke_after_verification(path, checked_offer, cancel):
            verify_file(path, checked_offer, cancel)
            cancellation.set()

        with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder:
            destination = Path(folder)
            destination.chmod(0o755)
            with patch.object(updates, "_verify_file", side_effect=revoke_after_verification):
                with self.assertRaisesRegex(updates.UpdateError, "Update cancelled"):
                    service.download(offer, destination, consent=True, cancel=cancellation)
            self.assertEqual(list(destination.iterdir()), [])
            destination.chmod(0o770)
            verified = service.download(offer, destination, consent=True)
            self.assertTrue(verified.manual_install_only)
            with patch.object(updates.subprocess, "Popen") as launch:
                with self.assertRaisesRegex(updates.UpdateError, "Open the verified download manually"):
                    service.install(verified, consent=True)
            launch.assert_not_called()
            self.assertEqual(list(destination.iterdir()), [verified.path])
            self.assertEqual(verified.path.read_bytes(), files[offer.url])

            private_under_shared = destination / "private"
            private_under_shared.mkdir(mode=0o700)
            nested = service.download(offer, private_under_shared, consent=True)
            self.assertTrue(nested.manual_install_only)
            self.assertEqual(nested.path.read_bytes(), files[offer.url])

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX ownership is native.")
    @patch.object(updates, "_linux_deb_opener_available", return_value=True)
    def test_linux_deb_refuses_replacement_with_identical_verified_bytes(self, _opener):
        # OpenAI-Codex_SourceCode02
        for replace_directory in (False, True):
            with self.subTest(directory=replace_directory):
                release, files = fixture(platform="linux")
                service = updates.UpdateService(Transport([release], files))
                offer = self.check(service, platform="linux")
                with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder:
                    root = Path(folder)
                    destination = root / "download"
                    destination.mkdir(mode=0o700)
                    verified = service.download(offer, destination, consent=True)
                    self.assertFalse(verified.manual_install_only)
                    if replace_directory:
                        destination.rename(root / "retained")
                        destination.mkdir(mode=0o700)
                    else:
                        verified.path.rename(root / "retained")
                    verified.path.write_bytes(files[offer.url])
                    verified.path.chmod(0o600)

                    with patch.object(updates.subprocess, "Popen") as launch:
                        with self.assertRaisesRegex(updates.UpdateError, "Open the verified download manually"):
                            service.install(verified, consent=True)
                        launch.assert_not_called()
                    self.assertEqual(verified.path.read_bytes(), files[offer.url])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dispatch selects the DEB handoff.")
    @patch.object(updates, "_linux_deb_opener_available", return_value=True)
    def test_revocation_or_path_replacement_after_verification_blocks_native_handoff(self, _opener):
        for reason in ("revoked", "replacement"):
            with self.subTest(reason=reason):
                release, files = fixture(platform="linux")
                service = updates.UpdateService(Transport([release], files))
                offer = self.check(service, platform="linux")
                cancellation = updates.UpdateCancellation()
                protect = updates._private_linux_installer
                with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as folder:
                    destination = Path(folder)
                    verified = service.download(offer, destination, consent=True)

                    @contextmanager
                    def interpose(path, checked_offer, cancel):
                        with protect(path, checked_offer, cancel) as guard:
                            if reason == "revoked":
                                cancellation.set()
                            else:
                                path.rename(destination / "retained")
                                with path.open("xb") as stream:
                                    stream.write(files[offer.url])
                                path.chmod(stat.S_IRUSR | stat.S_IWUSR)
                            yield guard

                    with patch.object(updates, "_private_linux_installer", side_effect=interpose), \
                            patch.object(updates.subprocess, "Popen") as launch:
                        with self.assertRaises(updates.UpdateError):
                            service.install(verified, consent=True, cancel=cancellation)
                    launch.assert_not_called()
                    self.assertEqual(verified.path.read_bytes(), files[offer.url])
                    self.assertIs(service._verified, verified)

    def test_failed_launch_consumes_permission_and_keeps_download(self):
        service, _, launcher, _ = self.service()
        launcher.side_effect = OSError("synthetic handler failure")
        offer = self.check(service)
        with tempfile.TemporaryDirectory() as folder:
            verified = service.download(offer, folder, consent=True)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)
            with self.assertRaises(updates.UpdateError):
                service.install(verified, consent=True)
            self.assertEqual(sha(verified.path.read_bytes()), offer.sha256)
            launcher.assert_called_once()


if __name__ == "__main__":
    unittest.main()
