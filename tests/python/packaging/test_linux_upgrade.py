"""Synthetic checks for Linux upgrade identity and refusal boundaries."""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import io
import os
import importlib.util
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

PACKAGING = Path(__file__).resolve().parents[3] / "packaging" / "linux"
SPEC = importlib.util.spec_from_file_location("shadowplayer_upgrade_guard_test", PACKAGING / "upgrade_guard.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def sample_archive(extra=()):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, kind, data in (
            ("ShadowPlayer", "dir", b""),
            ("ShadowPlayer/ShadowPlayer", "file", b"gui"),
            ("ShadowPlayer/ShadowPlayerPractice", "file", b"practice"),
            *extra,
        ):
            info = tarfile.TarInfo(name)
            info.mode = 0o755 if kind == "dir" else 0o644
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif kind == "link":
                info.type = tarfile.SYMTYPE
                info.linkname = data.decode()
                archive.addfile(info)
            else:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    return buffer


class LinuxUpgradeGuardTests(unittest.TestCase):
    def manifest(self, extra=()):
        with tarfile.open(fileobj=sample_archive(extra), mode="r:") as archive:
            return guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")

    def test_archive_refuses_traversal_links_duplicates_and_extra_roots(self):
        for entry in (
            ("ShadowPlayer/../other", "file", b"x"),
            ("ShadowPlayer/link", "link", b"../../other"),
            ("ShadowPlayer/ShadowPlayer", "file", b"duplicate"),
            ("Other/file", "file", b"x"),
        ):
            with self.subTest(entry=entry), self.assertRaises(guard.UpgradeError):
                self.manifest((entry,))

    @unittest.skipUnless(os.name == "posix", "POSIX symlink semantics")
    def test_tree_requires_exact_contents_and_does_not_follow_links(self):
        expected = self.manifest((("ShadowPlayer/link", "link", b"ShadowPlayer"),))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "ShadowPlayer"
            root.mkdir(mode=0o755)
            root.chmod(0o755)
            for name, data in (("ShadowPlayer", b"gui"), ("ShadowPlayerPractice", b"practice")):
                (root / name).write_bytes(data)
                (root / name).chmod(0o644)
            (root / "link").symlink_to("ShadowPlayer")
            guard.verify_tree(root, expected, root.stat().st_uid)
            (root / "unexpected").write_bytes(b"keep")
            with self.assertRaisesRegex(guard.UpgradeError, "tree_extra"):
                guard.verify_tree(root, expected, root.stat().st_uid)
            (root / "unexpected").unlink()
            (root / "ShadowPlayer").write_bytes(b"bad")
            with self.assertRaises(guard.UpgradeError):
                guard.verify_tree(root, expected, root.stat().st_uid)

    def test_noninteractive_consent_is_scoped_to_hosted_repository(self):
        hosted = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                  "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer", "SHADOWPLAYER_UPGRADE_CONSENT": "yes"}
        # OpenAI-Codex_ConsentWarningAZ: Hosted decisions must emit the exact warning once.
        for consent, expected in (("yes", True), ("no", False)):
            with self.subTest(consent=consent), \
                    patch.dict(guard.os.environ, {**hosted, "SHADOWPLAYER_UPGRADE_CONSENT": consent}, clear=True), \
                    patch("builtins.open", side_effect=AssertionError("Unexpected terminal access")) as terminal, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertIs(guard.confirm_upgrade(), expected)
                self.assertEqual(stderr.getvalue(), "ShadowPlayer 1.1.1 will replace the verified installation. "
                                 "Back up your learning data first. Continue? [yes/NO] \n")
                terminal.assert_not_called()
        for key, value in (("GITHUB_ACTIONS", "false"), ("RUNNER_ENVIRONMENT", "self-hosted"),
                           ("GITHUB_REPOSITORY", "other/repository"),
                           ("SHADOWPLAYER_UPGRADE_CONSENT", "maybe")):
            with self.subTest(key=key), patch.dict(guard.os.environ, {**hosted, key: value}, clear=True), \
                    patch("builtins.open", side_effect=OSError):
                self.assertFalse(guard.confirm_upgrade())

    def test_pins_and_unsupported_deb_actions_are_fixed(self):
        self.assertEqual(guard.PINS["deb"][2],
                         "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf")
        self.assertEqual(guard.PINS["tar"][2],
                         "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f")
        with patch.object(guard.os, "geteuid", return_value=0, create=True):
            for arguments in (["upgrade", "1.0.1", "1.1.1"], ["abort-upgrade"], ["install", "1.1.0"]):
                with self.subTest(arguments=arguments), self.assertRaises(guard.UpgradeError):
                    guard.deb_preinst(arguments, {})



# OpenAI-Codex_LinuxTreeGuard: synthetic descriptor and exchange boundaries.
@unittest.skipUnless(sys.platform.startswith("linux"), "Linux descriptor operations")
class LinuxTreeGuardTests(unittest.TestCase):
    def manifest(self, extra=()):
        with tarfile.open(fileobj=sample_archive(extra), mode="r:") as archive:
            return guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")

    def archive(self, path, extra=()):
        data = gzip.compress(sample_archive(extra).getvalue(), mtime=0)
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def tree(self, directory):
        archive = directory / "fixture.tar.gz"
        sha = self.archive(archive)
        expected = self.manifest()
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            guard.extract_tar(archive, fd, expected, sha)
            identities = guard.snapshot_tree_at(fd, "ShadowPlayer", expected, os.getuid())
        finally:
            os.close(fd)
        return expected, identities

    def test_verified_cleanup_removes_only_the_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            expected, identities = self.tree(directory)
            sentinel = directory / "unrelated"
            sentinel.write_bytes(b"keep")
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                guard.remove_verified_tree_at(fd, "ShadowPlayer", expected, os.getuid(), identities, fd)
            finally:
                os.close(fd)
            self.assertFalse((directory / "ShadowPlayer").exists())
            self.assertEqual(sentinel.read_bytes(), b"keep")
            self.assertEqual({path.name for path in directory.iterdir()}, {"fixture.tar.gz", "unrelated"})

    def test_extra_replacement_symlink_and_hardlink_are_preserved(self):
        for change in ("extra", "replacement", "symlink", "hardlink"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                expected, identities = self.tree(directory)
                root = directory / "ShadowPlayer"
                sentinel = directory / "unrelated"
                sentinel.write_bytes(b"gui")
                if change == "extra":
                    (root / "user-data").write_bytes(b"keep")
                else:
                    (root / "ShadowPlayer").unlink()
                    if change == "replacement":
                        (root / "ShadowPlayer").write_bytes(b"gui")
                        (root / "ShadowPlayer").chmod(0o644)
                    elif change == "symlink":
                        (root / "ShadowPlayer").symlink_to(sentinel)
                    else:
                        os.link(sentinel, root / "ShadowPlayer")
                fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    with self.assertRaises((guard.UpgradeError, OSError)):
                        guard.remove_verified_tree_at(fd, "ShadowPlayer", expected, os.getuid(), identities, fd)
                finally:
                    os.close(fd)
                self.assertEqual(sentinel.read_bytes(), b"gui")
                self.assertTrue((root / "ShadowPlayer").exists())
                if change == "extra":
                    self.assertEqual((root / "user-data").read_bytes(), b"keep")

    def test_replacement_at_rename_is_restored_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            expected, identities = self.tree(directory)
            original = guard.rename_at
            injected = False

            def replace_before_rename(source_fd, source, destination_fd, destination, flags):
                nonlocal injected
                if source == "ShadowPlayerPractice" and flags == 1 and not injected:
                    injected = True
                    os.rename(source, "saved", src_dir_fd=source_fd, dst_dir_fd=source_fd)
                    fd = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=source_fd)
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(b"practice")
                        os.fchmod(stream.fileno(), 0o644)
                return original(source_fd, source, destination_fd, destination, flags)

            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                with patch.object(guard, "rename_at", side_effect=replace_before_rename):
                    with self.assertRaises(guard.UpgradeError):
                        guard.remove_verified_tree_at(fd, "ShadowPlayer", expected, os.getuid(), identities, fd)
            finally:
                os.close(fd)
            self.assertTrue(injected)
            self.assertEqual((directory / "ShadowPlayer" / "saved").read_bytes(), b"practice")
            self.assertEqual((directory / "ShadowPlayer" / "ShadowPlayerPractice").read_bytes(), b"practice")

    def fixture_upgrade(self, directory):
        previous = directory / "ShadowPlayer_1.1.0_linux-x86_64.tar.gz"
        candidate = directory / "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"
        previous_sha = self.archive(previous)
        extra = (("ShadowPlayer/upgrade.py", "file", b"new"),)
        candidate_sha = self.archive(candidate, extra)
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            guard.extract_tar(previous, fd, self.manifest(), previous_sha)
        finally:
            os.close(fd)
        return previous, candidate, previous_sha, candidate_sha

    def invoke_upgrade(self, directory, previous, candidate, previous_sha, candidate_sha):
        pin = (previous.name, previous.stat().st_size, previous_sha)
        with patch.dict(guard.PINS, {"tar": pin}), patch.object(guard.os, "geteuid", return_value=1000), \
                patch.object(guard, "confirm_upgrade", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return guard.main_tar(["--target", str(directory / "ShadowPlayer"), "--previous", str(previous),
                                   "--candidate", str(candidate), "--sha256", candidate_sha])

    def test_exchange_success_and_partial_cleanup_never_rolls_back(self):
        for fail_cleanup in (False, True):
            with self.subTest(fail_cleanup=fail_cleanup), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                fixture = self.fixture_upgrade(directory)
                original = guard.remove_verified_tree_at

                def partial_cleanup(parent_fd, root_name, expected, owner, identities, quarantine_parent_fd):
                    if not fail_cleanup:
                        return original(parent_fd, root_name, expected, owner, identities, quarantine_parent_fd)
                    fd = os.open(root_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
                    try:
                        os.unlink("ShadowPlayerPractice", dir_fd=fd)
                    finally:
                        os.close(fd)
                    raise guard.UpgradeError("cleanup_preserved")

                with patch.object(guard, "remove_verified_tree_at", side_effect=partial_cleanup):
                    result = self.invoke_upgrade(directory, *fixture)
                self.assertEqual(result, 1 if fail_cleanup else 0)
                self.assertEqual((directory / "ShadowPlayer" / "upgrade.py").read_bytes(), b"new")
                stages = list(directory.glob(".shadowplayer-upgrade-*"))
                self.assertEqual(len(stages), 1 if fail_cleanup else 0)
                if fail_cleanup:
                    self.assertFalse((stages[0] / "ShadowPlayer" / "ShadowPlayerPractice").exists())

    def test_post_exchange_failure_rolls_back_only_complete_trees(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fixture = self.fixture_upgrade(directory)
            original_rename = guard.rename_at
            original_snapshot = guard.snapshot_tree_at
            swaps = 0
            injected = False

            def observe_rename(source_fd, source, destination_fd, destination, flags):
                nonlocal swaps
                result = original_rename(source_fd, source, destination_fd, destination, flags)
                if flags == 2:
                    swaps += 1
                return result

            def fail_once(parent_fd, root_name, expected, owner):
                nonlocal injected
                if swaps == 1 and not injected:
                    injected = True
                    raise guard.UpgradeError("tree_changed")
                return original_snapshot(parent_fd, root_name, expected, owner)

            with patch.object(guard, "rename_at", side_effect=observe_rename), \
                    patch.object(guard, "snapshot_tree_at", side_effect=fail_once):
                result = self.invoke_upgrade(directory, *fixture)
            self.assertEqual(result, 1)
            self.assertEqual(swaps, 2)
            self.assertFalse((directory / "ShadowPlayer" / "upgrade.py").exists())
            self.assertEqual((directory / "ShadowPlayer" / "ShadowPlayer").read_bytes(), b"gui")

    def test_partial_extraction_preserves_stage_without_deleting_unknown_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fixture = self.fixture_upgrade(directory)
            original = guard.extract_tar

            def fail_extract(path, stage_fd, expected, sha):
                original(path, stage_fd, expected, sha)
                fd = os.open("unrelated", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=stage_fd)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(b"keep")
                raise guard.UpgradeError("archive_file")

            with patch.object(guard, "extract_tar", side_effect=fail_extract):
                self.assertEqual(self.invoke_upgrade(directory, *fixture), 1)
            stages = list(directory.glob(".shadowplayer-upgrade-*"))
            self.assertEqual(len(stages), 1)
            self.assertEqual((stages[0] / "unrelated").read_bytes(), b"keep")
            self.assertFalse((directory / "ShadowPlayer" / "upgrade.py").exists())

# OpenAI-Codex_UpgradeLinuxAQ: exercise only the protocol and fixture helpers here.
PROBE_SPEC = importlib.util.spec_from_file_location(
    "shadowplayer_linux_upgrade_probe_test",
    Path(__file__).resolve().parents[1] / "integration" / "verify_linux_upgrade.py",
)
probe = importlib.util.module_from_spec(PROBE_SPEC)
PROBE_SPEC.loader.exec_module(probe)


class ProfileProbeContractTests(unittest.TestCase):
    def test_reply_is_single_strict_and_correlated(self):
        self.assertEqual(probe.profile_reply(b'{"id":1,"ok":true,"result":{}}\n', 1), {})
        self.assertIsNone(probe.profile_reply(b'{"id":1,"ok":false,"error":"delegate_error"}\n', 1))
        for line in (
            b'{"id":2,"ok":true,"result":{}}\n',
            b'{"id":true,"ok":true,"result":{}}\n',
            b'{"id":1,"ok":1,"result":{}}\n',
            b'{"id":1,"id":1,"ok":true,"result":{}}\n',
            b'{"id":1,"ok":true,"result":{"x":NaN}}\n',
            b'{"id":1,"ok":true,"result":{},"extra":0}\n',
            b'{"id":1,"ok":false,"error":"internal_error"}\n',
            b'{"id":1,"ok":true,"result":[]}\n',
            b'{"id":1,"ok":true,"result":{}}\n{}\n',
            b"x" * (probe._LIMIT + 1) + b"\n",
        ):
            with self.subTest(case=line[:48]):
                with self.assertRaises(ValueError):
                    probe.profile_reply(line, 1)

    # OpenAI-Codex_UpgradeLinuxAQ: A rejected unplanned reset must not mutate or retry.
    def test_unplanned_reset_requires_rejection_and_unchanged_fixture(self):
        fixture = object.__new__(probe.ProfileFixture)
        fixture.root = object()
        child = Mock()
        child.request.return_value = None
        with patch.object(probe, "fixture_snapshot", side_effect=[{"file": b"old"}, {"file": b"old"}]):
            fixture.reject_unplanned_reset(child)
        child.request.assert_called_once_with("profile_reset", {"confirmed": True})
        child.reset_mock()
        with patch.object(probe, "fixture_snapshot", side_effect=[{"file": b"old"}, {"file": b"new"}]):
            with self.assertRaisesRegex(ValueError, "^unplanned_reset_changed$"):
                fixture.reject_unplanned_reset(child)
        child.request.assert_called_once_with("profile_reset", {"confirmed": True})
        child.reset_mock()
        child.request.return_value = {"reset": False}
        with patch.object(probe, "fixture_snapshot", return_value={"file": b"old"}):
            with self.assertRaisesRegex(ValueError, "^unplanned_reset$"):
                fixture.reject_unplanned_reset(child)
        child.request.assert_called_once_with("profile_reset", {"confirmed": True})

    # OpenAI-Codex_ResetReplayAS: A faulty cancellation retaining the plan must be detected.
    def test_cancelled_plan_cannot_be_replayed_in_the_same_engine(self):
        fixture = object.__new__(probe.ProfileFixture)
        fixture.root = object()
        # OpenAI-Codex_FixtureAT: This path is passed only to the mocked probe.
        fixture.home = Path("synthetic-profile-home")
        fixture.unchanged = Mock()
        engine, entry, owner = object(), {}, 0
        pending = False
        notice = {"reset": True, "accepted": False, "updates": False, "lang": 0,
                  "remember": False, "stamp": "a" * 64}

        def faulty_engine(op, params):
            nonlocal pending
            if op == "profile_check":
                pending = True
                return notice
            if op == "profile_reset" and params["confirmed"] is True and pending:
                pending = False
                return dict(notice, reset=False)
            # Simulate the defect: a cancelled plan remains usable.
            return None

        with patch.object(probe, "ProfileProbe") as factory, \
                patch.object(probe, "fixture_snapshot", return_value={"canary": b"unchanged"}):
            child = factory.return_value.__enter__.return_value
            child.request.side_effect = faulty_engine
            with self.assertRaisesRegex(ValueError, "^unplanned_reset$"):
                fixture.exercise(engine, entry, owner)
        factory.assert_called_once_with(engine, entry, owner, fixture.home)
        self.assertEqual([call.args for call in child.request.call_args_list], [
            ("profile_reset", {"confirmed": True}),
            ("profile_check", {}),
            ("profile_reset", {"confirmed": False}),
            ("profile_reset", {"confirmed": True}),
        ])
        child.stop.assert_not_called()



    def test_view_rejects_boolean_numbers_and_unexpected_fields(self):
        view = {"reset": True, "accepted": False, "updates": False, "lang": 0,
                "remember": False, "stamp": "a" * 64}
        self.assertEqual(probe.profile_view(view), view)
        for patch in ({"lang": True}, {"lang": 5}, {"reset": 1}, {"stamp": "A" * 64},
                      {"stamp": "a" * 63}, {"extra": None}):
            with self.subTest(patch=patch):
                with self.assertRaises(ValueError):
                    probe.profile_view(dict(view, **patch))

    @unittest.skipUnless(sys.platform == "linux", "Linux fixture identity")
    def test_fixture_keeps_external_and_unknown_bytes_and_detects_changes(self):
        with tempfile.TemporaryDirectory() as raw:
            fixture = probe.ProfileFixture(Path(raw))
            fixture.unchanged()
            self.assertIn("canaries/workspace.zip", fixture.expected)
            self.assertIn("canaries/export.spvideo", fixture.expected)
            self.assertIn("bad-receipt-home/.config/ShadowPlayer/upgrade-reset-1.1.1.json",
                          fixture.expected)
            self.assertIn("home/.config/ShadowPlayer/unrelated.bin", fixture.expected)
            (fixture.canaries / "workspace.zip").write_bytes(b"changed synthetic canary")
            with self.assertRaises(ValueError):
                fixture.unchanged()


# OpenAI-Codex_UpgradeTarAR: real extraction is limited to the hosted synthetic runner.
@unittest.skipUnless(sys.platform == "linux"
                     and os.environ.get("GITHUB_ACTIONS") == "true"
                     and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                     and os.environ.get("RUNNER_OS") == "Linux"
                     and os.environ.get("GITHUB_REPOSITORY") == probe.REPOSITORY,
                     "GitHub-hosted synthetic extraction only")
class HostedTarDescriptorTests(unittest.TestCase):
    def test_extract_uses_and_closes_private_directory_descriptor(self):
        runner = probe.require_hosted()
        for valid in (True, False):
            with self.subTest(valid=valid), tempfile.TemporaryDirectory(
                    prefix="shadowplayer-upgrade-qa-", dir=runner) as temporary:
                work = Path(temporary)
                identity = probe.directory_identity(work.lstat())
                archive = work / "fixture.tar.gz"
                sha = LinuxTreeGuardTests().archive(archive)
                expected = LinuxTreeGuardTests().manifest()
                original = probe.guard.extract_tar
                descriptors = []

                def capture(path, fd, entries, checksum):
                    self.assertIs(type(fd), int)
                    self.assertEqual(probe.directory_identity(os.fstat(fd)), identity)
                    descriptors.append(fd)
                    return original(path, fd, entries, checksum)

                with patch.object(probe.guard, "extract_tar", side_effect=capture):
                    if valid:
                        probe.extract_previous(archive, work, runner, identity, expected, sha)
                    else:
                        with self.assertRaises(probe.guard.UpgradeError):
                            probe.extract_previous(archive, work, runner, identity, expected, "0" * 64)
                self.assertEqual(len(descriptors), 1)
                with self.assertRaises(OSError):
                    os.fstat(descriptors[0])
                if valid:
                    probe.guard.verify_tree(work / "ShadowPlayer", expected, os.getuid())
                else:
                    self.assertFalse((work / "ShadowPlayer").exists())
                self.assertEqual({p.name for p in work.iterdir()},
                                 {"fixture.tar.gz", "ShadowPlayer"} if valid else {"fixture.tar.gz"})

    def test_real_helper_upgrade_cancel_and_failure_with_synthetic_archives(self):
        runner = probe.require_hosted()
        with tempfile.TemporaryDirectory(prefix="shadowplayer-upgrade-input-", dir=runner) as inputs:
            inputs = Path(inputs)
            previous = inputs / "ShadowPlayer_1.1.0_linux-x86_64.tar.gz"
            candidate = inputs / "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"
            previous_sha = LinuxTreeGuardTests().archive(previous)
            pin = (previous.name, previous.stat().st_size, previous_sha)
            # Embed the real guard with a pin for this synthetic previous archive only.
            helper = (Path(guard.__file__).read_bytes()
                      + ("\nPINS['tar'] = " + repr(pin)
                         + "\nraise SystemExit(main_tar())\n").encode("ascii"))
            extra = (("ShadowPlayer/upgrade.py", "file", helper),
                     ("ShadowPlayer/ShadowPlayerEngine", "file", b"synthetic engine"))
            sha = LinuxTreeGuardTests().archive(candidate, extra)
            for scenario in ("upgrade", "cancel", "failure"):
                with self.subTest(scenario=scenario), tempfile.TemporaryDirectory(
                        prefix="shadowplayer-upgrade-qa-", dir=runner) as temporary:
                    work = Path(temporary)
                    identity = probe.directory_identity(work.lstat())
                    fixture = probe.ProfileFixture(work)
                    environment = probe.profile_environment(fixture.home)
                    environment.update({key: os.environ[key] for key in
                                        ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "GITHUB_REPOSITORY")})
                    environment["SHADOWPLAYER_UPGRADE_CONSENT"] = "no" if scenario == "cancel" else "yes"
                    with patch.dict(probe.guard.PINS, {"tar": pin}), \
                            patch.object(fixture, "exercise") as exercise:
                        probe.check_tar(previous, candidate, sha, scenario, work, environment,
                                        fixture, runner, identity)
                    self.assertEqual(exercise.call_count, int(scenario == "upgrade"))
                    fixture.unchanged()


    def test_replaced_identity_is_rejected_before_extraction(self):
        runner = probe.require_hosted()
        with tempfile.TemporaryDirectory(prefix="shadowplayer-upgrade-qa-", dir=runner) as temporary:
            work = Path(temporary)
            identity = probe.directory_identity(work.lstat())
            wrong = (identity[0], identity[1] + 1, *identity[2:])
            with patch.object(probe.guard, "extract_tar") as extract:
                with self.assertRaises(probe.guard.UpgradeError):
                    probe.extract_previous(work / "missing", work, runner, wrong, {}, "0" * 64)
            extract.assert_not_called()
            self.assertEqual(list(work.iterdir()), [])



# OpenAI-Codex_LinuxCheckAW: Exercise only the diagnostic boundary with synthetic failures.
class LinuxUpgradeDiagnosticTests(unittest.TestCase):
    def test_failure_detail_never_formats_untrusted_errors_or_arguments(self):
        secret = "/private/synthetic-user/private-file"
        for error, reason in ((OSError(secret), "io"), (ValueError(secret), "invalid"),
                              (probe.guard.UpgradeError(secret), "invalid"),
                              (probe.guard.UpgradeError("candidate_hash"), "candidate_hash")):
            with self.subTest(reason=reason):
                trace = probe.CheckTrace(secret, secret)
                trace.mark("candidate_hash")
                trace.fail(error)
                self.assertEqual(trace.primary, ("candidate_hash", reason))
                self.assertNotIn(secret, trace.detail())
                self.assertIn("kind=unknown scenario=unknown", trace.detail())
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            self.assertEqual(probe.main(["--kind", secret]), 1)
        self.assertNotIn(secret, output.getvalue())
        self.assertIn("stage=arguments reason=arguments", output.getvalue())
        self.assertTrue(output.getvalue().startswith("LINUX_UPGRADE_QA_FAIL\n"))

    def test_cleanup_failure_does_not_replace_primary_deb_failure(self):
        trace = probe.CheckTrace("deb", "upgrade")
        fixture = Mock()
        primary = probe.guard.UpgradeError("candidate_hash")
        cleanup = probe.guard.UpgradeError("tree_missing")
        with patch.object(probe.guard, "read_deb_manifest", side_effect=[{}, {}]), \
                patch.object(probe, "installed_version", side_effect=[
                    None, "1.1.0\ninstall ok installed", "1.1.0\ninstall ok installed"]), \
                patch.object(probe.os.path, "lexists", return_value=False), \
                patch.object(probe, "dpkg", side_effect=[0, primary]) as dpkg, \
                patch.object(probe.guard, "verify_deb", side_effect=[None, cleanup]):
            with self.assertRaises(probe.guard.UpgradeError) as caught:
                probe.check_deb(Path("old"), Path("new"), "upgrade", Path("work"), {}, fixture, trace)
        self.assertIs(caught.exception, primary)
        self.assertEqual(trace.primary, ("candidate_install", "candidate_hash"))
        self.assertEqual(trace.cleanup, ("cleanup_verify", "tree_missing"))
        self.assertEqual(dpkg.call_count, 2)  # An unverified installation must not be removed.

    def test_cleanup_only_failure_is_reported_and_not_suppressed(self):
        trace = probe.CheckTrace("tar", "cancel")
        with self.assertRaises(OSError):
            with probe.cleanup_guard(trace, "temporary_cleanup"):
                raise OSError("/private/synthetic")
        self.assertEqual(trace.primary, ("temporary_cleanup", "io"))
        self.assertEqual(trace.cleanup, ("temporary_cleanup", "io"))
        self.assertNotIn("/private", trace.detail())

    def test_success_keeps_the_existing_fixed_summary(self):
        output, errors = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(probe, "require_hosted", return_value=Path(temporary)), \
                patch.object(probe, "hosted_file", side_effect=lambda path, _: path), \
                patch.object(probe.guard, "pinned_file", side_effect=lambda path, _: path), \
                patch.object(probe, "candidate_sha", return_value="a" * 64), \
                patch.object(probe, "ProfileFixture") as fixture, \
                patch.object(probe, "check_deb") as check, \
                patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                                        "GITHUB_REPOSITORY": probe.REPOSITORY}), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            fixture.return_value.home = Path(temporary)
            result = probe.main(["--kind", "deb", "--scenario", "upgrade",
                                 "--previous", "old", "--candidate", "new"])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "LINUX_UPGRADE_QA_OK kind=deb scenario=upgrade\n")
        self.assertEqual(errors.getvalue(), "")
        check.assert_called_once()
        self.assertEqual(check.call_args.args[-1].kind, "deb")
        fixture.return_value.unchanged.assert_called_once()


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_UpgradeLinuxAQ
# OpenAI-Codex_UpgradeTarAR
# OpenAI-Codex_ResetReplayAS
# OpenAI-Codex_LinuxCheckAW
