"""Synthetic tests of the hosted package receipt and consent boundary.

OpenAI-Codex_GitHubREPOManager02
OpenAI-Codex_SourceCode03
OpenAI-Codex_SourceCode02
"""

from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.python.integration import verify_candidate_handoff as proof

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
try:
    from shadowplayer_worker.app import update_service
finally:
    sys.path.pop(0)


class CandidateHandoffTests(unittest.TestCase):
    run_identity = ("1" * 40, "123456789", "2")

    def fixture(self, runner, config, *, directory_name=None):
        root = runner / (directory_name or f"{config.directory_prefix}-{self.run_identity[1]}-{self.run_identity[2]}")
        root.mkdir()
        payloads = {config.primary: b"synthetic package A", config.secondary: b"synthetic package B"}
        hashes = []
        for name, content in payloads.items():
            (root / name).write_bytes(content)
            hashes.append(hashlib.sha256(content).hexdigest())
        (root / config.sums).write_bytes(
            "".join(f"{digest}  {name}\n" for name, digest in zip(payloads, hashes, strict=True)).encode("ascii"),
        )
        return root, tuple(hashes)

    def test_same_package_receipts_on_both_platforms(self):
        for config, expected_names in (
            (proof.WINDOWS, (proof.WINDOWS.secondary,)),
            (proof.LINUX, (proof.LINUX.primary, proof.LINUX.secondary)),
        ):
            with (self.subTest(platform=config.platform), tempfile.TemporaryDirectory() as temp,
                  patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used")),
                  patch.object(proof, "_prove_native", autospec=True) as prove_native):
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                original = {file.name: file.read_bytes() for file in root.iterdir()}
                receipts = proof._verify(update_service, config, runner, self.run_identity, hashes)
                expected = [
                    "|".join((*self.run_identity, name, str(len(original[name])), hashlib.sha256(original[name]).hexdigest()))
                    for name in expected_names
                ]
                self.assertEqual(receipts, expected)
                prove_native.assert_called_once()
                updates, destination, package_set, kind, native_transport, asset = prove_native.call_args.args
                self.assertIs(updates, update_service)
                self.assertEqual(destination, runner)
                self.assertIs(package_set, config)
                self.assertEqual(kind, "setup" if config is proof.WINDOWS else "deb")
                self.assertIsInstance(native_transport, proof.LocalTransport)
                self.assertEqual(native_transport.requests, 0)
                self.assertEqual(asset, proof._measure(root / expected_names[0]))
                self.assertEqual({file.name: file.read_bytes() for file in root.iterdir()}, original)
                self.assertEqual(list(runner.iterdir()), [root])

    # OpenAI-Codex_SourceCode02: retain the old handoff and verify the 1.1.0 upgrade.
    def test_candidate_accepts_110_but_not_itself_or_a_newer_install(self):
        for config in (proof.WINDOWS, proof.LINUX):
            with self.subTest(platform=config.platform), tempfile.TemporaryDirectory() as temp:
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                packages, checksum, sums = proof._read_artifacts(root, config, hashes)
                asset = packages[config.secondary]
                kind = "setup" if config is proof.WINDOWS else "tar"
                for current in (proof.CURRENT_TAG, "Snapshot-v1.1.0"):
                    transport = proof.LocalTransport(root, packages, checksum, sums, asset)
                    service = update_service.UpdateService(transport=transport)
                    offer = proof._check_offer(update_service, service, config, kind, transport, asset,
                                               lambda: False, current_tag=current)
                    self.assertEqual((offer.tag, offer.version), ("Snapshot-v1.1.1", "1.1.1"))
                    self.assertEqual(transport.requests, 2)
                for current in (proof.CANDIDATE_TAG, "Snapshot-v1.1.2"):
                    transport = proof.LocalTransport(root, packages, checksum, sums, asset)
                    service = update_service.UpdateService(transport=transport)
                    self.assertIsNone(service.check(current, platform=config.platform, channel="snapshot",
                                                    kind=kind, consent=True))
                    self.assertEqual(transport.requests, 1)

    def test_only_hosted_deb_retention_passes_the_run_and_attempt_to_native_proof(self):
        for config in (proof.WINDOWS, proof.LINUX):
            with (self.subTest(platform=config.platform), tempfile.TemporaryDirectory() as temp,
                  patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used")),
                  patch.object(proof, "_prove_native", autospec=True) as prove_native):
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                original = {file.name: file.read_bytes() for file in root.iterdir()}
                receipts = proof._verify(update_service, config, runner, self.run_identity, hashes,
                                         retain_linux_deb=config is proof.LINUX)
                prove_native.assert_called_once()
                self.assertEqual(len(prove_native.call_args.args), 6)
                if config is proof.LINUX:
                    self.assertEqual(prove_native.call_args.kwargs, {"linux_run": self.run_identity[1:]})
                    expected_names = (config.primary, config.secondary)
                else:
                    self.assertEqual(prove_native.call_args.kwargs, {})
                    expected_names = (config.secondary,)
                self.assertEqual(receipts, [
                    "|".join((*self.run_identity, name, str(len(original[name])),
                              hashlib.sha256(original[name]).hexdigest()))
                    for name in expected_names
                ])
                self.assertEqual({file.name: file.read_bytes() for file in root.iterdir()}, original)
                self.assertEqual(list(runner.iterdir()), [root])

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid() != 0, "Requires an unprivileged Linux user.")
    def test_native_deb_retains_the_original_update_download_and_rejects_reuse(self):
        config = proof.LINUX
        with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as temp:
            runner = Path(temp)
            root, hashes = self.fixture(runner, config)
            packages, checksum, sums = proof._read_artifacts(root, config, hashes)
            expected = packages[config.primary]
            original = root / expected.name
            destination = runner / "shadowplayer-linux-update-123456789-2"
            retained = destination / expected.name
            download = update_service.UpdateService.download
            downloads = []

            def capture_download(service, offer, directory, *, consent):
                verified = download(service, offer, directory, consent=consent)
                info = verified.path.stat()
                downloads.append((verified.path, info.st_dev, info.st_ino))
                return verified

            def new_transport():
                return proof.LocalTransport(root, packages, checksum, sums, expected)

            with (patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used")),
                  patch.object(update_service, "_linux_deb_opener_available", return_value=True) as opener,
                  patch.object(update_service.UpdateService, "download", capture_download)):
                transport = new_transport()
                proof._prove_native(update_service, runner, config, "deb", transport, expected,
                                    linux_run=self.run_identity[1:])
                info = retained.lstat()
                self.assertEqual(downloads, [(retained, info.st_dev, info.st_ino)])
                self.assertEqual(opener.call_count, 2)
                self.assertEqual(transport.requests, 3)
                self.assertEqual(list(destination.iterdir()), [retained])
                self.assertEqual(stat.S_IMODE(destination.lstat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
                self.assertEqual(info.st_nlink, 1)
                self.assertEqual(info.st_uid, os.geteuid())
                self.assertFalse(os.path.samefile(retained, original))
                self.assertEqual(proof._measure(retained), expected)

                replay = new_transport()
                with self.assertRaisesRegex(proof.ProofError, "download directory already exists"):
                    proof._prove_native(update_service, runner, config, "deb", replay, expected,
                                        linux_run=self.run_identity[1:])
                self.assertEqual(replay.requests, 0)
                self.assertEqual(downloads, [(retained, info.st_dev, info.st_ino)])
                self.assertEqual(proof._identity(retained.lstat()), proof._identity(info))
                self.assertEqual(proof._measure(retained), expected)
                self.assertEqual(proof._measure(original), expected)

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid() != 0, "Requires an unprivileged Linux user.")
    def test_native_deb_rejects_a_preexisting_link_or_unvalidated_run_before_download(self):
        config = proof.LINUX
        with tempfile.TemporaryDirectory(dir=Path.home().resolve(strict=True)) as temp:
            runner = Path(temp)
            root, hashes = self.fixture(runner, config)
            packages, checksum, sums = proof._read_artifacts(root, config, hashes)
            expected = packages[config.primary]
            link = runner / "shadowplayer-linux-update-123456789-2"
            link.symlink_to(root, target_is_directory=True)
            transport = proof.LocalTransport(root, packages, checksum, sums, expected)
            with patch.object(update_service.UpdateService, "download") as download:
                for identity in (self.run_identity[1:], ("../../outside", "2"), ("123456789", "02")):
                    with self.subTest(identity=identity), self.assertRaises(proof.ProofError):
                        proof._prove_native(update_service, runner, config, "deb", transport, expected,
                                            linux_run=identity)
                download.assert_not_called()
            self.assertEqual(transport.requests, 0)
            self.assertTrue(link.is_symlink())
            self.assertEqual(proof._measure(root / expected.name), expected)

    def test_native_failure_prevents_a_receipt(self):
        for config in (proof.WINDOWS, proof.LINUX):
            with (self.subTest(platform=config.platform), tempfile.TemporaryDirectory() as temp,
                  patch.object(proof, "_prove_native", autospec=True,
                               side_effect=proof.ProofError("synthetic native failure")) as prove_native):
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                with self.assertRaisesRegex(proof.ProofError, "^synthetic native failure$"):
                    proof._verify(update_service, config, runner, self.run_identity, hashes)
                prove_native.assert_called_once()
                self.assertEqual(list(runner.iterdir()), [root])

    def test_linux_temp_checks_each_ancestor_without_changing_permissions(self):
        uid = 1001
        ancestor = Mock()
        runner = Mock(parents=(ancestor,))
        runner.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=uid)
        ancestor.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        proof._require_linux_temp(runner, uid)
        for mode, owner in (
            (stat.S_IFDIR | 0o775, uid),
            (stat.S_IFDIR | 0o1777, 0),
            (stat.S_IFDIR | 0o755, uid + 1),
            (stat.S_IFLNK | 0o755, uid),
        ):
            with self.subTest(mode=mode, owner=owner), self.assertRaises(proof.UnprotectedRunnerTemp):
                ancestor.lstat.return_value = SimpleNamespace(st_mode=mode, st_uid=owner)
                proof._require_linux_temp(runner, uid)

    def test_linux_temp_failure_reports_only_a_fixed_code(self):
        with (patch.object(proof, "_host_inputs", side_effect=proof.UnprotectedRunnerTemp("synthetic path")),
              patch("builtins.print") as output):
            self.assertEqual(proof.main(), 1)
        output.assert_called_once_with("CANDIDATE_HANDOFF_FAILED_LINUX_TEMP_UNPROTECTED", file=sys.stderr)

    def test_tar_download_does_not_call_install(self):
        config = proof.LINUX
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, config)
            packages, checksum, sums = proof._read_artifacts(root, config, hashes)
            expected = packages[config.secondary]
            transport = proof.LocalTransport(root, packages, checksum, sums, expected)
            with patch.object(update_service.UpdateService, "install", autospec=True) as install:
                self.assertEqual(proof._prove(update_service, runner, config, "tar", transport, expected), expected)
            install.assert_not_called()

    def test_stale_approval_is_rejected_after_a_new_check(self):
        config = proof.WINDOWS
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, config)
            packages, checksum, sums = proof._read_artifacts(root, config, hashes)
            expected = packages[config.secondary]

            def new_transport():
                return proof.LocalTransport(root, packages, checksum, sums, expected)

            download_dir = runner / "approvals"
            download_dir.mkdir()
            launcher = Mock()
            service = update_service.UpdateService(transport=new_transport(), launcher=launcher)
            options = {"platform": "windows", "channel": "snapshot", "kind": "setup", "consent": True}
            old_offer = service.check(proof.CURRENT_TAG, **options)
            old_verified = service.download(old_offer, download_dir, consent=True)
            service.transport = new_transport()
            new_offer = service.check(proof.CURRENT_TAG, **options)
            self.assertEqual(new_offer, old_offer)
            self.assertIsNot(new_offer, old_offer)
            before = old_verified.path.read_bytes()
            with self.assertRaises(update_service.UpdateError):
                service.download(old_offer, download_dir, consent=True)
            with self.assertRaises(update_service.UpdateError):
                service.install(old_verified, consent=True)
            self.assertEqual(service.transport.requests, 2)
            self.assertEqual(list(download_dir.iterdir()), [old_verified.path])
            self.assertEqual(old_verified.path.read_bytes(), before)
            launcher.assert_not_called()

    def test_refused_download_that_writes_is_detected_without_handoff(self):
        config = proof.WINDOWS
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, config)

            def inconsistent_download(_service, _offer, destination, *, consent):
                self.assertFalse(consent)
                (destination / "unexpected.txt").write_bytes(b"synthetic refusal side effect")
                raise update_service.UpdateError("Explicit consent is required.")

            with (patch.object(update_service.UpdateService, "download", inconsistent_download),
                  patch.object(update_service.UpdateService, "install") as install,
                  self.assertRaises(proof.ProofError)):
                proof._verify(update_service, config, runner, self.run_identity, hashes)
            install.assert_not_called()
            self.assertEqual(list(runner.iterdir()), [root])

    def test_mutated_package_at_transport_is_rejected_without_handoff(self):
        config = proof.WINDOWS
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, config)
            selected = root / config.secondary
            open_original = proof.LocalTransport.open

            def mutate_on_download(transport, url):
                if transport.requests == 2:
                    selected.write_bytes(b"!" * selected.stat().st_size)
                return open_original(transport, url)

            with (patch.object(proof.LocalTransport, "open", mutate_on_download),
                  patch.object(update_service.UpdateService, "install") as install,
                  self.assertRaises(update_service.UpdateError)):
                proof._verify(update_service, config, runner, self.run_identity, hashes)
            install.assert_not_called()
            self.assertEqual(list(runner.iterdir()), [root])

    def test_artifact_set_checksum_and_hash_fail_before_a_handoff(self):
        config = proof.WINDOWS
        for tamper in ("extra", "sums", "hash"):
            with self.subTest(tamper=tamper), tempfile.TemporaryDirectory() as temp:
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                if tamper == "extra":
                    (root / "unexpected.txt").write_bytes(b"extra")
                elif tamper == "sums":
                    (root / config.sums).write_bytes(b"wrong sums")
                else:
                    (root / config.primary).write_bytes(b"different package")
                with (patch.object(update_service.UpdateService, "install") as install,
                      self.assertRaises(proof.ProofError)):
                    proof._verify(update_service, config, runner, self.run_identity, hashes)
                install.assert_not_called()

    def test_cli_failure_prints_no_receipt(self):
        with (patch.object(proof, "_host_inputs", side_effect=proof.ProofError("synthetic failure")),
              patch("builtins.print") as output):
            self.assertEqual(proof.main(), 1)
        output.assert_called_once_with("CANDIDATE_HANDOFF_FAILED", file=sys.stderr)

    # OpenAI-Codex_SourceCode03
    def windows_setup_environment(self, runner, hashes):
        return {
            "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": proof.REPOSITORY,
            "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/Source_Code",
            "GITHUB_JOB": "installed-candidate", "RUNNER_ENVIRONMENT": "github-hosted",
            "RUNNER_ARCH": "X64", "RUNNER_OS": "Windows",
            "CANDIDATE_KIND": "exe", "CANDIDATE_SCENARIO": "v110-setup-upgrade",
            "GITHUB_SHA": self.run_identity[0], "CANDIDATE_SOURCE_SHA": self.run_identity[0],
            "GITHUB_RUN_ID": self.run_identity[1], "GITHUB_RUN_ATTEMPT": self.run_identity[2],
            "RUNNER_TEMP": str(runner),
            "CANDIDATE_PRIMARY_SHA256": hashes[0], "CANDIDATE_SECONDARY_SHA256": hashes[1],
        }

    def test_windows_setup_modes_require_the_exact_hosted_job_and_arguments(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(proof, "_windows_setup_toolchain") as toolchain:
            runner = Path(temp).resolve()
            hashes = ("a" * 64, "b" * 64)
            env = self.windows_setup_environment(runner, hashes)
            args = dict(platform="win32", os_name="nt", isolated=1, no_bytecode=1,
                        argv=["probe", proof.PREPARE_WINDOWS_SETUP], executable="pinned",
                        script="probe", version=(3, 14, 11))
            for scenario in ("snapshot-setup-upgrade", "v110-setup-upgrade"):
                with self.subTest(scenario=scenario):
                    self.assertEqual(proof._windows_setup_inputs(
                        {**env, "CANDIDATE_SCENARIO": scenario}, **args),
                        (toolchain.return_value, runner, self.run_identity, hashes, None))
            cases = (
                ("GITHUB_JOB", "build"), ("CANDIDATE_KIND", "msi"), ("CANDIDATE_SCENARIO", "setup-upgrade"),
                ("CANDIDATE_SCENARIO", "snapshot-setup-upgrade/.."), ("CANDIDATE_SCENARIO", "v110-upgrade"),
                ("GITHUB_EVENT_NAME", "workflow_dispatch"), ("GITHUB_REF", "refs/heads/Website"),
                ("GITHUB_REPOSITORY", "other/ShadowPlayer"), ("RUNNER_ENVIRONMENT", "self-hosted"),
                ("RUNNER_ARCH", "ARM64"), ("RUNNER_OS", "Linux"), ("GITHUB_RUN_ATTEMPT", "02"),
                ("GITHUB_RUN_ID", ".."), ("CANDIDATE_SOURCE_SHA", "2" * 40),
                ("CANDIDATE_PRIMARY_SHA256", "A" * 64), ("CANDIDATE_SETUP_FILE_RECEIPT", ""),
            )
            toolchain.reset_mock()
            for key, value in cases:
                with self.subTest(key=key), self.assertRaises(proof.ProofError):
                    proof._windows_setup_inputs({**env, key: value}, **args)
            for override in (dict(platform="linux"), dict(os_name="posix"), dict(isolated=0),
                             dict(no_bytecode=0), dict(argv=["probe", proof.PREPARE_WINDOWS_SETUP, "path"]),
                             dict(argv=["probe", proof.CHECK_WINDOWS_SETUP])):
                with self.subTest(override=override), self.assertRaises(proof.ProofError):
                    proof._windows_setup_inputs(env, **{**args, **override})
            toolchain.assert_not_called()

    def test_windows_setup_receipt_rejects_noncanonical_or_unbounded_fields(self):
        run = self.run_identity
        asset = proof.Asset(proof.WINDOWS.secondary, 12, "a" * 64)
        suffix = "a1b2_c3d"
        identity = (0, 2**100, 12, 1900000000000000000)
        receipt = proof._windows_setup_receipt(run, asset, suffix, identity)
        self.assertEqual(proof._windows_setup_receipt_suffix(receipt, run, asset.sha256), suffix)
        for index, bad in (
            (0, "2" * 40), (1, "000" + run[1]), (2, "03"), (3, "anything.exe"),
            (4, "+12"), (4, "0"), (4, str(proof.PACKAGE_LIMIT + 1)), (5, "b" * 64),
            (6, "ABC12345"), (6, "../setup"), (6, "a" * 9),
            (7, "-1"), (7, str(2**64)), (8, "0"), (8, str(2**128)),
            (9, "0"), (9, str(2**63)), (9, "\uff11\uff12"),
        ):
            fields = receipt.split("|")
            fields[index] = bad
            with self.subTest(field=index, bad=bad), self.assertRaises(proof.ProofError):
                proof._windows_setup_receipt_suffix("|".join(fields), run, asset.sha256)
        for extra in ("\n", "\r", " ", "|extra", "0" * 500):
            with self.subTest(extra=extra[:7]), self.assertRaises(proof.ProofError):
                proof._windows_setup_receipt_suffix(receipt + extra, run, asset.sha256)

    def test_windows_setup_prepare_and_check_bind_to_one_retained_file_without_second_download(self):
        for scenario, artifacts in (("snapshot-setup-upgrade", "candidate-exe-snapshot-setup-upgrade"),
                                    ("v110-setup-upgrade", "candidate-exe-v110-setup-upgrade")):
            with self.subTest(scenario=scenario):
                self._assert_windows_setup_prepare_and_check(scenario, artifacts)

    # OpenAI-Codex_SourceCode02: bind both published scenarios to their own artifact directory.
    def _assert_windows_setup_prepare_and_check(self, scenario, artifacts):
        self.assertEqual(proof._windows_setup_artifacts(scenario), artifacts)
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, proof.WINDOWS, directory_name=proof._windows_setup_artifacts(scenario))
            original = {file.name: file.read_bytes() for file in root.iterdir()}
            destination = proof._windows_setup_destination(runner, self.run_identity[1:])
            private = destination / ".shadowplayer-update-a1b2_c3d"
            target = private / proof.WINDOWS.secondary

            def fake_native(updates, supplied_runner, config, kind, transport, asset, *, windows_run):
                self.assertIs(updates, update_service)
                self.assertEqual((supplied_runner, config, kind, windows_run),
                                 (runner, proof.WINDOWS, "setup", self.run_identity[1:]))
                self.assertIsInstance(transport, proof.LocalTransport)
                private.mkdir(parents=True)
                sums_url = f"{proof.DOWNLOAD_ROOT}/{proof.CANDIDATE_TAG}/{config.sums}"
                expected = (proof.RELEASES_API, sums_url, asset.url)
                for index, url in enumerate(expected):
                    with transport.open(url) as response:
                        payload = response.read()
                    if index == 2:
                        target.write_bytes(payload)
                return target, proof._identity(target.lstat())

            with (patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used")),
                  patch.object(proof, "_prove_native", side_effect=fake_native) as native):
                receipt = proof._prepare_windows_setup(update_service, runner, self.run_identity, hashes, scenario=scenario)
                native.assert_called_once()
            self.assertEqual({file.name: file.read_bytes() for file in root.iterdir()}, original)
            self.assertEqual(receipt.split("|")[:7], [
                *self.run_identity, target.name, str(len(original[target.name])), hashes[1], "a1b2_c3d",
            ])
            with (patch.object(proof, "_windows_write_open_error", return_value=32) as write_probe,
                  patch.object(proof.LocalTransport, "open", side_effect=AssertionError("Repeated download")),
                  patch.object(update_service.UpdateService, "install", side_effect=AssertionError("Install used"))):
                self.assertEqual(proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario),
                                 "CANDIDATE_SETUP_IDENTITY_OK")
                write_probe.assert_called_once_with(target)
                fields = receipt.split("|")
                fields[8] = str(int(fields[8]) + 1)
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, "|".join(fields), scenario=scenario)
                (private / "unexpected").write_bytes(b"extra")
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)
                (private / "unexpected").unlink()
                with patch.object(proof, "_windows_write_open_error", return_value=None):
                    with self.assertRaises(proof.ProofError):
                        proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)
                (root / proof.WINDOWS.primary).write_bytes(b"tampered")
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)

    @unittest.skipUnless(sys.platform == "win32" and os.name == "nt", "Requires Windows sharing and file identity.")
    def test_windows_setup_native_proof_retains_download_and_requires_live_read_lease(self):
        scenario = "v110-setup-upgrade"
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            root, hashes = self.fixture(runner, proof.WINDOWS, directory_name=proof._windows_setup_artifacts(scenario))
            original = root / proof.WINDOWS.secondary
            download = update_service.UpdateService.download
            observed = []

            def capture_download(service, offer, destination, *, consent):
                verified = download(service, offer, destination, consent=consent)
                observed.append((verified.path, proof._identity(verified.path.lstat())))
                return verified

            with (patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used")),
                  patch.object(update_service.subprocess, "Popen", side_effect=AssertionError("Process launched")),
                  patch.object(update_service.UpdateService, "download", capture_download)):
                receipt = proof._prepare_windows_setup(update_service, runner, self.run_identity, hashes, scenario=scenario)
                self.assertEqual(len(observed), 1)
                path, identity = observed[0]
                self.assertEqual(proof._identity(path.lstat()), identity)
                self.assertFalse(os.path.samefile(original, path))
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)
                with ExitStack() as leases:
                    pin = update_service._windows_path_locker()
                    for directory in reversed(path.parents):
                        pin(directory, leases, directory=True)
                    pin(path, leases, directory=False)
                    self.assertEqual(proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario),
                                     "CANDIDATE_SETUP_IDENTITY_OK")
                with self.assertRaisesRegex(proof.ProofError, "download directory already exists"):
                    proof._prepare_windows_setup(update_service, runner, self.run_identity, hashes, scenario=scenario)
                self.assertEqual(len(observed), 1)

                hard_link = runner / "synthetic-hard-link"
                os.link(path, hard_link)
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)
                hard_link.unlink()
                # Keep the original allocated to rule out reuse of its file ID.
                original_download = runner / "synthetic-original-download"
                path.replace(original_download)
                path.write_bytes(original_download.read_bytes())
                with self.assertRaises(proof.ProofError):
                    proof._check_windows_setup(runner, self.run_identity, hashes, receipt, scenario=scenario)

    @unittest.skipUnless(sys.platform == "win32" and os.name == "nt", "Requires native Windows paths.")
    def test_windows_setup_guard_rejects_unpinned_python_script_and_hard_link(self):
        with tempfile.TemporaryDirectory() as temp:
            runner = Path(temp).resolve()
            workspace = runner / "workspace"
            script = workspace / "tests" / "python" / "integration" / "verify_candidate_handoff.py"
            tool_cache = runner / "tools"
            python = tool_cache / "Python" / "3.14.11" / "x64" / "python.exe"
            for fixture_path in (script, python):
                fixture_path.parent.mkdir(parents=True)
                fixture_path.write_bytes(b"synthetic fixture, never executed")
            env = self.windows_setup_environment(runner, ("a" * 64, "b" * 64))
            env.update(GITHUB_WORKSPACE=str(workspace), RUNNER_TOOL_CACHE=str(tool_cache),
                       SHADOWPLAYER_UPDATE_TEST_PYTHON=str(python))
            args = dict(platform="win32", os_name="nt", isolated=1, no_bytecode=1,
                        argv=[str(script), proof.PREPARE_WINDOWS_SETUP], executable=str(python),
                        script=str(script), version=(3, 14, 11))
            self.assertEqual(proof._windows_setup_inputs(env, **args)[0], workspace)
            for override in (dict(version=(3, 14, 12)), dict(executable=str(runner / "python.exe")),
                             dict(argv=[str(runner / script.name), proof.PREPARE_WINDOWS_SETUP])):
                with self.subTest(override=override), self.assertRaises(proof.ProofError):
                    proof._windows_setup_inputs(env, **{**args, **override})
            with self.assertRaises(proof.ProofError):
                proof._windows_setup_inputs({**env, "SHADOWPLAYER_UPDATE_TEST_PYTHON": str(script)}, **args)
            os.link(python, runner / "synthetic-tool-hard-link")
            with self.assertRaises(proof.ProofError):
                proof._windows_setup_inputs(env, **args)

    def test_windows_setup_main_emits_only_one_line_and_never_imports_updater_when_checking(self):
        for mode in (proof.PREPARE_WINDOWS_SETUP, proof.CHECK_WINDOWS_SETUP):
            with (self.subTest(mode=mode), patch.object(proof.sys, "argv", ["probe", mode]),
                  patch.dict(proof.os.environ, {"CANDIDATE_SCENARIO": "v110-setup-upgrade"}),
                  patch.object(proof, "_windows_setup_inputs",
                               return_value=(Path("source"), Path("temp"), self.run_identity, (), "receipt")),
                  patch.object(proof, "_import_updates") as import_updates,
                  patch.object(proof, "_prepare_windows_setup", return_value="synthetic|receipt") as prepare,
                  patch.object(proof, "_check_windows_setup", return_value="CANDIDATE_SETUP_IDENTITY_OK") as check,
                  patch("builtins.print") as output):
                self.assertEqual(proof.main(), 0)
                if mode == proof.PREPARE_WINDOWS_SETUP:
                    prepare.assert_called_once()
                    check.assert_not_called()
                    output.assert_called_once_with("synthetic|receipt")
                else:
                    import_updates.assert_not_called()
                    prepare.assert_not_called()
                    check.assert_called_once()
                    output.assert_called_once_with("CANDIDATE_SETUP_IDENTITY_OK")
                output.reset_mock()
                check.side_effect = prepare.side_effect = proof.ProofError("private path")
                self.assertEqual(proof.main(), 1)
                output.assert_called_once_with("CANDIDATE_HANDOFF_FAILED", file=sys.stderr)

    def test_host_rejects_wrong_trigger_job_or_run_identity_and_arguments(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": proof.REPOSITORY,
                "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/Source_Code", "GITHUB_JOB": "build",
                "RUNNER_ENVIRONMENT": "github-hosted", "RUNNER_ARCH": "X64", "RUNNER_OS": "Windows",
                "GITHUB_SHA": self.run_identity[0], "CANDIDATE_SOURCE_SHA": self.run_identity[0], "GITHUB_RUN_ID": self.run_identity[1],
                "GITHUB_RUN_ATTEMPT": self.run_identity[2], "RUNNER_TEMP": str(Path(temp).resolve()),
                "CANDIDATE_PRIMARY_SHA256": "a" * 64, "CANDIDATE_SECONDARY_SHA256": "b" * 64,
            }
            inputs = proof._host_inputs(env, "win32", 1, 1, ["probe"])
            self.assertEqual(inputs[2], self.run_identity)
            for key, bad in (
                ("GITHUB_EVENT_NAME", "workflow_dispatch"), ("GITHUB_JOB", "installed-candidate"),
                ("GITHUB_REF", "refs/heads/other"), ("CANDIDATE_SOURCE_SHA", "2" * 40),
                ("GITHUB_RUN_ID", "../123"), ("GITHUB_RUN_ATTEMPT", "02"),
                ("CANDIDATE_PRIMARY_SHA256", "A" * 64),
            ):
                with self.subTest(key=key), self.assertRaises(proof.ProofError):
                    proof._host_inputs({**env, key: bad}, "win32", 1, 1, ["probe"])
            with self.assertRaises(proof.ProofError):
                proof._host_inputs(env, "win32", 1, 1, ["probe", "external-path"])


if __name__ == "__main__":
    unittest.main()
