"""Exercise native update sessions without network access or installer execution.

OpenAI-Codex_Update
"""

import hashlib
import os
from pathlib import Path
import sys
from dataclasses import replace
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_update as native
from shadowplayer_worker.app import update_service as updates


def offer(platform, version="1.1.2", kind=None):
    kind = kind or ("setup" if platform == "windows" else "deb")
    suffix = {"setup": "_x64-setup.exe", "deb": "_amd64.deb",
              "tar": "_linux-x86_64.tar.gz"}[kind]
    name = "ShadowPlayer_" + version + suffix
    tag = "Snapshot-v" + version
    return updates.Offer(tag, version, "snapshot", platform, kind, name, 12, "a" * 64,
                         updates._url(tag, name))


class FakeService(updates.UpdateService):
    """Keep the production offer validation; replace all I/O and launching."""

    def __init__(self, selected=None):
        super().__init__()
        self.selected = selected
        self.calls = []
        self.hook = None
        self.unavailable = False
        self.manual = False
        self.outside = None

    def check_result(self, current_version, **options):
        self.calls.append(("check", current_version, options))
        if self.hook:
            self.hook()
        return updates.UpdateCheckResult(self.selected, self.unavailable)

    def download(self, selected, directory, *, consent, cancel):
        self.calls.append(("download", selected, directory, consent, cancel))
        path = (self.outside or directory) / selected.name
        path.write_bytes(b"test payload")
        return updates.Verified(selected, path, manual_install_only=self.manual)

    def install(self, verified, *, consent, cancel):
        self.calls.append(("install", verified, consent, cancel))
        return SimpleNamespace(wait=lambda: 0)


class NativeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.network = patch.object(updates.HttpTransport, "open", side_effect=AssertionError("No network"))
        self.launch = patch.object(updates.subprocess, "Popen", side_effect=AssertionError("No process"))
        self.network.start()
        self.launch.start()
        self.addCleanup(self.network.stop)
        self.addCleanup(self.launch.stop)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve()

    def session(self, platform="windows", selected=None, authorize=lambda automatic: True):
        service = FakeService(selected)
        session = native.NativeUpdate(service=service, platform=platform, authorize=authorize,
                                      directory_factory=lambda _: self.directory)
        self.addCleanup(session.close)
        return session, service

    def assert_error(self, code, action):
        with self.assertRaises(native.NativeUpdateError) as raised:
            action()
        self.assertEqual(raised.exception.code, code)
        self.assertEqual(str(raised.exception), code)

    def test_each_operation_requires_exact_consent_and_no_extra_fields(self):
        session, service = self.session()
        for op in ("update_check", "update_download", "update_install"):
            for value in (False, None, 1, "true"):
                with self.subTest(op=op, value=value):
                    self.assert_error("consent_required", lambda: session.handle(op, {"consent": value}))
            for params in ({}, {"consent": True, "url": "https://example.invalid"}, []):
                with self.subTest(op=op, params=params):
                    self.assert_error("invalid_request", lambda: session.handle(op, params))
        self.assert_error("invalid_request", lambda: session.handle("update_other", {"consent": True}))
        self.assertEqual(service.calls, [])

    def test_check_download_and_install_bind_the_same_offer(self):
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                selected = offer(platform)
                session, service = self.session(platform, selected)
                result = session.handle("update_check", {"consent": True})
                self.assertEqual(result, {"available": True, "version": "1.1.2", "url": selected.url,
                                          "sha256": selected.sha256, "bytes": selected.size})
                self.assertEqual(service.calls[0][1], "Snapshot-v1.1.1")
                self.assertEqual(service.calls[0][2]["platform"], platform)
                self.assertEqual(service.calls[0][2]["channel"], "snapshot")
                self.assertEqual(session.handle("update_download", {"consent": True}),
                                 {"downloaded": True, "sha256": selected.sha256})
                self.assertIs(service.calls[1][1], selected)
                self.assertIs(service.calls[1][3], True)
                self.assert_error("no_offer", lambda: session.handle("update_download", {"consent": True}))
                self.assertEqual(session.handle("update_install", {"consent": True}), {"started": True})
                self.assertIs(service.calls[2][1].offer, selected)
                self.assertIs(service.calls[2][2], True)
                self.assert_error("no_download", lambda: session.handle("update_install", {"consent": True}))
                self.assertEqual([entry[0] for entry in service.calls], ["check", "download", "install"])

    def test_no_offer_and_unavailable_packages_do_not_authorize_download(self):
        session, service = self.session()
        self.assertEqual(session.handle("update_check", {"consent": True}),
                         {"available": False, "version": "", "url": "", "sha256": "", "bytes": 0})
        service.unavailable = True
        self.assert_error("check_failed", lambda: session.handle("update_check", {"consent": True}))
        self.assert_error("no_offer", lambda: session.handle("update_download", {"consent": True}))
        self.assertEqual([entry[0] for entry in service.calls], ["check", "check"])

    def test_fresh_only_old_and_unsupported_offers_are_rejected(self):
        for selected, code in ((offer("windows", "1.1.0"), "check_failed"),
                               (offer("windows", "1.1.1"), "unsupported"),
                               (offer("linux", kind="tar"), "unsupported")):
            with self.subTest(selected=selected):
                session, service = self.session(selected.platform, selected)
                self.assert_error(code, lambda: session.handle("update_check", {"consent": True}))
                self.assert_error("no_offer", lambda: session.handle("update_download", {"consent": True}))
                self.assertEqual([entry[0] for entry in service.calls], ["check"])

    def test_stable_promotion_and_newer_release_keep_the_verified_offer(self):
        # OpenAI-Codex_UpdateIntent: exercise the same bound offer through both confirmations.
        for platform in ("windows", "linux"):
            for version in ("1.1.1", "1.2.0"):
                with self.subTest(platform=platform, version=version):
                    selected = offer(platform, version)
                    tag = "v" + version
                    selected = replace(selected, tag=tag, channel="release",
                                       url=updates._url(tag, selected.name))
                    session, service = self.session(platform, selected)
                    result = session.handle("update_check", {"consent": True})
                    self.assertEqual(result["url"], selected.url)
                    session.handle("update_download", {"consent": True})
                    self.assertEqual(session.handle("update_install", {"consent": True}), {"started": True})
                    self.assertIs(service.calls[2][1].offer, selected)

    def test_release_downgrades_and_mismatched_channels_are_rejected(self):
        for platform in ("windows", "linux"):
            selected = offer(platform, "1.1.0")
            tag = "v1.1.0"
            old = replace(selected, tag=tag, channel="release", url=updates._url(tag, selected.name))
            current = offer(platform, "1.1.1")
            bad_channel = replace(current, channel="release")
            for candidate in (old, bad_channel):
                with self.subTest(platform=platform, candidate=candidate):
                    session, service = self.session(platform, candidate)
                    with self.assertRaises(native.NativeUpdateError):
                        session.handle("update_check", {"consent": True})
                    self.assert_error("no_offer", lambda: session.handle("update_download", {"consent": True}))
                    self.assertEqual([entry[0] for entry in service.calls], ["check"])

    def test_revocation_during_check_never_publishes_an_offer(self):
        # OpenAI-Codex_UpdateRecheck: revoke before publishing any result.
        allowed = [True]
        session, service = self.session(selected=offer("windows"), authorize=lambda _: allowed[0])
        service.hook = lambda: allowed.__setitem__(0, False)
        self.assert_error("consent_required", lambda: session.handle("update_check", {"consent": True}))
        self.assert_error("closed", lambda: session.handle("update_download", {"consent": True}))
        self.assertEqual([entry[0] for entry in service.calls], ["check"])

    def test_automatic_check_requires_its_own_permission(self):
        checks = []
        def authorize(automatic):
            checks.append(automatic)
            return not automatic
        session, service = self.session(selected=offer("linux"), platform="linux", authorize=authorize)
        self.assert_error("consent_required", lambda: session.handle("update_check_auto", {"consent": True}))
        self.assertEqual(service.calls, [])
        self.assertIn(True, checks)
        other, service = self.session(selected=offer("linux"), platform="linux", authorize=authorize)
        self.assertTrue(other.handle("update_check", {"consent": True})["available"])
        self.assertIn(False, checks)

    def test_changed_profile_cannot_use_an_earlier_offer(self):
        stamp = ["first"]
        session, service = self.session(selected=offer("windows"), authorize=lambda _: stamp[0])
        session.handle("update_check", {"consent": True})
        stamp[0] = "replacement"
        self.assert_error("consent_required", lambda: session.handle("update_download", {"consent": True}))
        self.assertEqual([entry[0] for entry in service.calls], ["check"])

    def test_cleanup_only_removes_exact_unhanded_staged_bytes(self):
        stage = self.directory / "private-stage"
        stage.mkdir(mode=0o700)
        payload = stage / "package.deb"
        payload.write_bytes(b"synthetic package")
        digest = hashlib.sha256(b"synthetic package").hexdigest()
        root = (stage, native._stage_identity(stage, directory=True))
        record = (payload, root[1], native._stage_identity(payload), digest)
        payload.write_bytes(b"modified package")
        native._cleanup_stage(root, record)
        self.assertEqual(payload.read_bytes(), b"modified package")
        payload.write_bytes(b"synthetic package")
        native._cleanup_stage(root, record)
        self.assertFalse(stage.exists())

    def test_cleanup_preserves_linked_payload(self):
        stage = self.directory / "linked-stage"
        stage.mkdir(mode=0o700)
        payload = stage / "package.deb"
        payload.write_bytes(b"synthetic package")
        root = (stage, native._stage_identity(stage, directory=True))
        record = (payload, root[1], native._stage_identity(payload),
                  hashlib.sha256(b"synthetic package").hexdigest())
        other = self.directory / "other"
        os.link(payload, other)
        native._cleanup_stage(root, record)
        self.assertEqual(other.read_bytes(), b"synthetic package")
        self.assertTrue(payload.exists())

    def test_failed_recheck_revokes_previous_offer_and_sanitizes_errors(self):
        session, service = self.session(selected=offer("windows"))
        session.handle("update_check", {"consent": True})
        def fail():
            raise RuntimeError("private diagnostic")
        service.hook = fail
        self.assert_error("check_failed", lambda: session.handle("update_check", {"consent": True}))
        self.assert_error("no_offer", lambda: session.handle("update_download", {"consent": True}))
        self.assertEqual([entry[0] for entry in service.calls], ["check", "check"])

    def test_outside_download_and_manual_handoff_cannot_start(self):
        session, service = self.session(selected=offer("windows"))
        session.handle("update_check", {"consent": True})
        service.outside = self.directory.parent
        # The fake must not write outside the isolated test directory.
        with patch.object(service, "download", return_value=updates.Verified(
                service.selected, self.directory.parent / service.selected.name)):
            self.assert_error("download_failed", lambda: session.handle("update_download", {"consent": True}))
        service.outside = None
        service.manual = True
        session.handle("update_download", {"consent": True})
        self.assert_error("unsupported", lambda: session.handle("update_install", {"consent": True}))
        self.assertNotIn("install", [entry[0] for entry in service.calls])

    def test_close_during_check_revokes_late_result_and_busy_reentry(self):
        session, service = self.session(selected=offer("windows"))
        observed = []
        def close_in_check():
            try:
                session.handle("update_check", {"consent": True})
            except native.NativeUpdateError as error:
                observed.append(error.code)
            session.close()
        service.hook = close_in_check
        self.assert_error("closed", lambda: session.handle("update_check", {"consent": True}))
        self.assertEqual(observed, ["busy"])
        self.assertTrue(service.calls[0][2]["cancel"].is_set())
        self.assert_error("closed", lambda: session.handle("update_download", {"consent": True}))
        self.assertEqual([entry[0] for entry in service.calls], ["check"])


if __name__ == "__main__":
    unittest.main()
