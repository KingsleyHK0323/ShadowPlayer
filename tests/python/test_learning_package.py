"""Signal Catch package checks. OpenAI-Codex_learning_package."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker import learning_package as package


class PackageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "demo.zip"
        self.policy = package.PlayStyle()
        for i in range(20):
            action = -1 if i < 10 else 1
            self.policy.record(978000 + i / 32, 80 * action, 5, action)
        self.assertTrue(self.policy.train())

    def archive(self, rows, version_ok=True):
        payload = json.dumps(rows).encode()
        with ZipFile(self.path, "w") as archive:
            archive.writestr("manifest.json", package._manifest(
                payload if version_ok else b"changed", len(rows)))
            archive.writestr("samples.json", payload)

    def test_round_trip_only_frozen_examples(self):
        self.policy.record(978001, 12, 4, 0)
        package.save_package(self.policy, self.path)
        with ZipFile(self.path) as archive:
            self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
            self.assertEqual(json.loads(archive.read("samples.json"))[0], [0, -80, 5, -1])
        before = self.path.read_bytes()
        restored = package.load_package(self.path)
        self.assertEqual(restored.sample_count, 20)
        self.assertEqual(restored.trained_samples(), self.policy.trained_samples())
        self.assertEqual([restored.predict(x, 5) for x in [-80, 80, 0]], [-1, 1, None])
        self.assertEqual(before, self.path.read_bytes())

    def test_no_overwrite_or_partial_output(self):
        self.path.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            package.save_package(self.policy, self.path)
        with patch.object(package.os, "fsync", side_effect=OSError("mock failure")):
            with self.assertRaises(OSError):
                package.save_package(self.policy, self.path.with_suffix(".new"))
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_reject_untrained(self):
        self.policy.clear()
        with self.assertRaises(ValueError):
            package.save_package(self.policy, self.path)
        self.assertFalse(self.path.exists())

    def test_reject_corruption_and_unexpected_members(self):
        self.archive(self.policy.trained_samples(), False)
        with self.assertRaises(ValueError):
            package.load_package(self.path)
        self.archive(self.policy.trained_samples())
        with ZipFile(self.path, "a") as archive:
            archive.writestr("../extra", b"blocked")
        with self.assertRaises(ValueError):
            package.load_package(self.path)
        for value in (b"broken", bytes(package.LIMIT + 1)):
            self.path.write_bytes(value)
            with self.assertRaises(ValueError):
                package.load_package(self.path)

    def test_reject_invalid_samples_even_with_matching_checksum(self):
        rows = list(self.policy.trained_samples())
        for first in ([1, 0, 0, 0], [0, 481, 0, -1], [0, 0, 301, 0],
                      [0, 0, 0, True], [0, float("nan"), 8, 0], [0, 1], {}):
            self.archive([first] + rows[1:])
            with self.assertRaises(ValueError):
                package.load_package(self.path)
        self.archive(rows * 103)
        with self.assertRaises(ValueError):
            package.load_package(self.path)


if __name__ == "__main__":
    unittest.main()
