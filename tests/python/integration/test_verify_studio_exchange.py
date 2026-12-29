"""Synthetic contract tests for Studio exchange. OpenAI-Codex_studio_exchange_qa."""

from pathlib import Path
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import verify_studio_exchange as exchange


def host(system, job):
    return {
        "system": system,
        "image": "ubuntu24" if system == "Linux" else "win25-vs2026",
        "architecture": "x86_64",
        "runner_environment": "github-hosted",
        "implementation": "CPython",
        "python": "3.14.11",
        "repository": exchange.REPOSITORY,
        "run_id": "12345",
        "run_attempt": "2",
        "job": job,
        "commit": "a" * 40,
    }


class StudioExchangeTests(unittest.TestCase):
    def setUp(self):
        # Preserve synthetic fixtures for inspection; never remove user data.
        self.root = Path(tempfile.mkdtemp(prefix="shadowplayer-studio-test-")).absolute()
        self.linux = host("Linux", exchange.LINUX_EXPORT)
        self.windows = host("Windows", exchange.WINDOWS_EXCHANGE)
        self.final = host("Linux", exchange.LINUX_VERIFY)
        env = patch.dict(os.environ, {"STUDIO_EXCHANGE_SOURCE_SHA256": "c" * 64})
        tracked = patch.object(exchange, "_tracked_source_digest", return_value="c" * 64)
        env.start()
        tracked.start()
        self.addCleanup(env.stop)
        self.addCleanup(tracked.stop)

    def test_hosted_identity_checks_environment_and_source_digest(self):
        environment = {
            "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
            "RUNNER_OS": "Linux", "RUNNER_ARCH": "X64", "ImageOS": "ubuntu24",
            "GITHUB_REPOSITORY": exchange.REPOSITORY, "GITHUB_RUN_ID": "12345",
            "GITHUB_RUN_ATTEMPT": "2", "GITHUB_JOB": exchange.LINUX_EXPORT,
            "GITHUB_SHA": "a" * 40, "GITHUB_REF": "refs/heads/Source_Code",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_WORKFLOW_REF": exchange.REPOSITORY + "/.github/workflows/"
                                   + exchange.WORKFLOW + "@refs/heads/Source_Code",
            "GITHUB_WORKFLOW": "Studio data exchange",
            "STUDIO_EXCHANGE_SOURCE_SHA256": "c" * 64,
        }
        with patch.dict(os.environ, environment, clear=True), \
             patch.object(exchange.platform, "system", return_value="Linux"), \
             patch.object(exchange.platform, "machine", return_value="x86_64"), \
             patch.object(exchange.platform, "python_implementation", return_value="CPython"), \
             patch.object(exchange.sys, "version_info", (3, 14, 11)), \
             patch.object(exchange.subprocess, "run", return_value=SimpleNamespace(stdout="a" * 40)):
            self.assertEqual(exchange.host_identity(), self.linux)
            for value in ("", "C" * 64, "d" * 64):
                with self.subTest(value=value), patch.dict(os.environ, {"STUDIO_EXCHANGE_SOURCE_SHA256": value}):
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.host_identity()

    def test_tracked_digest_uses_relative_paths_and_normalizes_line_endings(self):
        source = self.root / "src/python/shadowplayer_worker/a.py"
        verifier = self.root / "tests/python/integration/verify_studio_exchange.py"
        source.parent.mkdir(parents=True)
        verifier.parent.mkdir(parents=True)
        source.write_bytes(b"value = 1\r\n")
        verifier.write_bytes(b"pass\r")
        source_name = b"src/python/shadowplayer_worker/a.py"
        verifier_name = b"tests/python/integration/verify_studio_exchange.py"
        expected = exchange.digest(source_name + b"\0value = 1\n\0"
                                   + verifier_name + b"\0pass\n\0")
        with patch.object(exchange, "SOURCE_ROOT", self.root), \
             patch.object(exchange.subprocess, "check_output",
                          return_value=verifier_name + b"\0" + source_name + b"\0"):
            # The real digest implementation is exercised with a synthetic checkout.
            self.assertEqual(StudioExchangeTests.real_tracked_digest(), expected)

    real_tracked_digest = staticmethod(exchange._tracked_source_digest)

    def test_strict_json_and_type_preservation(self):
        self.assertNotEqual(exchange.canonical(0), exchange.canonical(0.0))
        self.assertNotEqual(exchange.canonical(False), exchange.canonical(0))
        for invalid in (b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff'):
            with self.subTest(invalid=invalid), self.assertRaises(exchange.ExchangeError):
                exchange.parse_json(invalid)
        with self.assertRaises(exchange.ExchangeError):
            exchange.parse_json(b"123", 2)

    def test_peer_identity_rejects_wrong_run_attempt_commit_and_job(self):
        files = {name: b"x" for name in exchange.DATA_NAMES}
        with patch.object(exchange, "source_hashes", return_value=[]):
            receipt = exchange._receipt(self.linux, files)
            exchange._validate_receipt(receipt, self.windows)
            for key, value in (("run_id", "12346"), ("run_attempt", "1"),
                               ("commit", "b" * 40), ("job", exchange.LINUX_VERIFY),
                               ("image", "self-hosted")):
                with self.subTest(key=key):
                    changed = {**receipt, "producer": {**receipt["producer"], key: value}}
                    with self.assertRaises(exchange.ExchangeError):
                        exchange._validate_receipt(changed, self.windows)
            with self.assertRaises(exchange.ExchangeError):
                exchange._validate_receipt(receipt, self.final)
            for invalid in ("d" * 64, "C" * 64, None):
                with self.subTest(tree_sha256=invalid):
                    changed = {**receipt, "source": {**receipt["source"], "tree_sha256": invalid}}
                    with self.assertRaises(exchange.ExchangeError):
                        exchange._validate_receipt(changed, self.windows)

    def test_synthetic_bidirectional_roundtrip_and_no_overwrite(self):
        first, second = self.root / "linux", self.root / "windows"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(first)
                before = (first / exchange.RECEIPT).read_bytes()
                with self.assertRaises(exchange.ExchangeError):
                    exchange.export(first)
                self.assertEqual((first / exchange.RECEIPT).read_bytes(), before)
            with patch.object(exchange, "host_identity", return_value=self.windows):
                exchange.verify(first)
                exchange.export(second)
            with patch.object(exchange, "host_identity", return_value=self.final):
                exchange.verify(second)
                with self.assertRaises(exchange.ExchangeError):
                    exchange.verify(first)

    def test_tampered_payload_and_rehashed_semantic_forgery_are_rejected(self):
        original = self.root / "original"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(original)
            receipt = exchange.parse_json((original / exchange.RECEIPT).read_bytes())
            for rehash in (False, True):
                with self.subTest(rehash=rehash):
                    altered = self.root / ("rehash" if rehash else "tampered")
                    altered.mkdir()
                    for name in exchange.DATA_NAMES:
                        data = (original / name).read_bytes()
                        if name == "manual.json":
                            data = data.replace(b"Synthetic card", b"Different card")
                            self.assertNotEqual(data, (original / name).read_bytes())
                        exchange.write_new(altered / name, data)
                    altered_receipt = exchange.parse_json(exchange.canonical(receipt))
                    if rehash:
                        data = (altered / "manual.json").read_bytes()
                        row = next(item for item in altered_receipt["artifacts"]
                                   if item["name"] == "manual.json")
                        row.update(size_bytes=len(data), sha256=exchange.digest(data))
                    exchange.write_new(altered / exchange.RECEIPT, exchange.canonical(altered_receipt))
                    with patch.object(exchange, "host_identity", return_value=self.windows):
                        with self.assertRaises(exchange.ExchangeError):
                            exchange.verify(altered)

    def test_extra_entries_and_untrusted_model_are_rejected(self):
        directory = self.root / "extra"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(directory)
            exchange.write_new(directory / "unexpected.json", b"{}")
            with patch.object(exchange, "host_identity", return_value=self.windows):
                with self.assertRaises(exchange.ExchangeError):
                    exchange.verify(directory)
        documents = exchange.document_fixtures()
        with self.assertRaises(ValueError):
            exchange.VideoModel.from_bytes(documents["model.spvideo"], trusted_reviews=False)


if __name__ == "__main__":
    unittest.main()
