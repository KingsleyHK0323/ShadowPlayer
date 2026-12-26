"""Synthetic tests of the hosted package receipt and consent boundary.

OpenAI-Codex_GitHubREPOManager02
"""

import hashlib
from pathlib import Path
import sys
import tempfile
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

    def fixture(self, runner, config):
        root = runner / f"{config.directory_prefix}-{self.run_identity[1]}-{self.run_identity[2]}"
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
                  patch.object(update_service.HttpTransport, "open", side_effect=AssertionError("Network used"))):
                runner = Path(temp).resolve()
                root, hashes = self.fixture(runner, config)
                original = {file.name: file.read_bytes() for file in root.iterdir()}
                receipts = proof._verify(update_service, config, runner, self.run_identity, hashes)
                expected = [
                    "|".join((*self.run_identity, name, str(len(original[name])), hashlib.sha256(original[name]).hexdigest()))
                    for name in expected_names
                ]
                self.assertEqual(receipts, expected)
                self.assertEqual({file.name: file.read_bytes() for file in root.iterdir()}, original)
                self.assertEqual(list(runner.iterdir()), [root])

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
