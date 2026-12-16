"""Dependency-free tests for the ShadowPlayer Python worker and export module.

Run with: python -m unittest tests.python.cli.test_worker_health
           python -m unittest tests.python.cli.test_export_data
           (or: python tests/python/cli/test_worker_health.py
                python tests/python/cli/test_export_data.py)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKER_PATH = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "worker.py"
EXPORT_PATH = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "export_data.py"


class TestWorkerHealth(unittest.TestCase):
    """Tests for the worker --health command."""

    def test_health_returns_valid_json(self):
        """--health should exit 0 and emit valid JSON."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH), "--health"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["protocol_version"], "1.0.0")
        self.assertEqual(data["worker_identity"], "shadowplayer-worker-python")
        self.assertEqual(data["availability_status"], "available")

    def test_no_args_prints_help_and_returns_2(self):
        """No arguments should print help and exit 2."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--health", result.stderr)

    def test_unknown_arg_returns_2(self):
        """Unknown arguments should exit 2."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH), "--unknown"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


class TestExportData(unittest.TestCase):
    """Tests for the export_data --export and --verify commands."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="shadowplayer_export_test_"))
        self.source_dir = self.tmpdir / "source_data"
        self.source_dir.mkdir()
        (self.source_dir / "file_a.txt").write_text("hello")
        (self.source_dir / "file_b.txt").write_text("world")
        subdir = self.source_dir / "sub"
        subdir.mkdir()
        (subdir / "file_c.txt").write_text("nested")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_export_creates_valid_zip(self):
        """--export should create a ZIP containing all files."""
        output_zip = self.tmpdir / "output.zip"
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.source_dir)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["verified"])
        self.assertEqual(data["total_files"], 3)
        self.assertTrue(output_zip.exists())

    def test_export_missing_source_returns_1(self):
        """Missing source directory should exit 1."""
        output_zip = self.tmpdir / "output.zip"
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.tmpdir / "nonexistent")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stderr)
        self.assertIn("error", data)

    def test_verify_valid_archive(self):
        """--verify on a valid ZIP should return valid: true."""
        output_zip = self.tmpdir / "output.zip"
        subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.source_dir)],
            capture_output=True,
            text=True,
        )
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--verify", str(output_zip)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertTrue(data["valid"])

    def test_verify_invalid_archive(self):
        """--verify on a non-ZIP file should return valid: false."""
        bad_zip = self.tmpdir / "bad.zip"
        bad_zip.write_text("not a zip file")
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--verify", str(bad_zip)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertFalse(data["valid"])

    def test_no_args_prints_help_and_returns_2(self):
        """No arguments should print help and exit 2."""
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--export", result.stderr)
        self.assertIn("--verify", result.stderr)


class TestSafeExport(unittest.TestCase):
    """Exercise the CLI in process with isolated synthetic files."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source"
        (self.source / "one" / "two").mkdir(parents=True)
        (self.source / "one" / "two" / "sample.txt").write_bytes(b"synthetic data")
        self.target = self.root / "backup.zip"
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
        from shadowplayer_worker.cli import export_data
        self.module = export_data

    def invoke(self, *args):
        import contextlib
        import io

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = self.module.main(list(map(str, args)))
        return status, out.getvalue(), err.getvalue()

    def test_nested_backup_and_no_overwrite(self):
        import zipfile

        status, output, errors = self.invoke("--export", self.target, self.source)
        self.assertEqual((status, errors), (0, ""))
        result = json.loads(output)
        self.assertEqual((result["total_files"], result["total_bytes"]), (1, 14))
        self.assertTrue(result["verified"])
        self.assertNotIn(str(self.root), output)
        original = self.target.read_bytes()
        with zipfile.ZipFile(self.target) as archive:
            self.assertEqual(archive.read("one/two/sample.txt"), b"synthetic data")
            self.assertIsNone(archive.testzip())
        self.assertEqual(self.invoke("--export", self.target, self.source)[0], 1)
        self.assertEqual(self.target.read_bytes(), original)
        import os
        fd = os.open(self.target, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        try:
            self.assertEqual(self.module._identity(os.lstat(self.target)),
                             self.module._identity(os.fstat(fd)))
        finally:
            os.close(fd)
        if not self.module.verify_archive(self.target):
            identity = self.module._identity(self.target.stat())
            with self.module._open_checked(self.target, identity) as stream:
                with zipfile.ZipFile(stream) as archive:
                    self.assertIsNone(archive.testzip())
            self.fail("The verified backup was rejected")
        self.assertEqual(json.loads(self.invoke("--verify", self.target)[1])["valid"], True)

    def test_source_and_usage_checked_before_writes(self):
        inside = self.source / "new" / "backup.zip"
        for args in (("--export", inside, self.source),
                     ("--export", self.target, self.root / "missing"),
                     ("--export", self.source, self.source)):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args)[0], 1)
                self.assertFalse(inside.parent.exists())
                self.assertFalse(self.target.exists())
        for args in (("--export", "--verify", self.target, self.source),
                     ("--verify", self.target, "--sha256", "a" * 64),
                     ("--verify-learning-zip", self.target, "--sha256", "bad"),
                     ("--export", self.target), ("--unknown-secret",)):
            with self.subTest(args=args):
                status, out, err = self.invoke(*args)
                self.assertEqual(status, 2)
                self.assertNotIn(str(self.root), out + err)
                self.assertNotIn("unknown-secret", out + err)
                self.assertFalse(self.target.exists())

    def test_changed_source_and_scan_errors_do_not_publish(self):
        from unittest.mock import patch

        original = self.module._scan_source
        calls = 0

        def changed(root):
            nonlocal calls
            calls += 1
            if calls == 2:
                (self.source / "one" / "two" / "sample.txt").write_bytes(b"changed")
            return original(root)

        with patch.object(self.module, "_scan_source", side_effect=changed):
            self.assertEqual(self.invoke("--export", self.target, self.source)[0], 1)
        self.assertFalse(self.target.exists())
        with patch.object(self.module.os, "scandir", side_effect=PermissionError):
            self.assertEqual(self.invoke("--export", self.target, self.source)[0], 1)
        self.assertFalse(self.target.exists())
        self.assertEqual({p.name for p in self.root.iterdir()}, {"source"})

    def test_uncached_identity_and_replaced_file(self):
        from unittest.mock import patch

        class CachedEntry:
            def __init__(self, entry):
                self.name, self.path = entry.name, entry.path

            def stat(self, **kwargs):
                raise AssertionError("Cached directory identity must not be used")

        scandir = self.module.os.scandir

        class Entries:
            def __init__(self, path):
                self.entries = scandir(path)

            def __enter__(self):
                return (CachedEntry(entry) for entry in self.entries)

            def __exit__(self, *args):
                self.entries.close()

        with patch.object(self.module.os, "scandir", side_effect=Entries):
            self.module.export_data(self.target, self.source)
        sample = self.source / "one" / "two" / "sample.txt"
        identity = self.module._identity(sample.stat())
        replacement = self.root / "replacement"
        replacement.write_bytes(b"synthetic data")
        replacement.replace(sample)
        with self.assertRaises(OSError):
            self.module._open_checked(sample, identity)

    def test_crc_is_not_learning_validation_and_errors_are_private(self):
        import zipfile

        with zipfile.ZipFile(self.target, "w") as archive:
            archive.writestr("private-marker", b"private-marker")
        status, out, err = self.invoke("--verify", self.target)
        self.assertEqual((status, json.loads(out)["valid"], err), (0, True, ""))
        status, out, err = self.invoke("--verify-learning-zip", self.target)
        self.assertEqual((status, json.loads(out)["valid"], err), (1, False, ""))
        self.assertNotIn(str(self.root), out + err)
        self.assertNotIn("private-marker", out + err)
        self.target.write_bytes(b"x" * (self.module._CHUNK * 2 + 1))
        self.assertEqual(self.invoke("--verify-learning-zip", self.target)[0], 1)

    def test_learning_versions_and_full_archive_hash(self):
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.teaching import visual_teaching as visual
        from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
        import hashlib

        rows = tuple((i * 0.05, -80 if i % 2 else 80, 5, -1 if i % 2 else 1)
                     for i in range(20))
        policy = package.PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        quality = {"schema": "shadowplayer-teach-quality/1", "observations": 20,
                   "direction_labels": 20, "merged_short_press_intervals": 0,
                   "merged_short_press_extra_taps": 0, "ambiguous_skipped_intervals": 0}
        variants = []
        for version, quality_value in ((1, None), (2, quality)):
            policy.teach_quality = quality_value
            path = self.root / f"legacy{version}.zip"
            package.save_package(policy, path)
            variants.append((version, path.read_bytes()))
        continuous = package.PlayStyle()
        for i in range(20):
            continuous.record(i * 0.05, -80 if i % 2 else 80, 5, -0.75 if i % 2 else 0.75)
        self.assertTrue(continuous.train())
        path = self.root / "legacy3.zip"
        package.save_package(continuous, path)
        variants.append((3, path.read_bytes()))
        policy.teach_quality = None
        options = {"source_category": "manual_keyboard", "consent_scope": "this_local_export_only"}
        variants.append((4, package.prepare_package_preview(policy, **options).data))
        temporal_rows = tuple((i * 0.05, (i % 2) * 10, 50, i % 2) for i in range(20))
        temporal_policy = package.PlayStyle()
        for row in temporal_rows:
            temporal_policy.record(*row)
        self.assertTrue(temporal_policy.train())
        temporal = TemporalImitation.fit(temporal_rows, tuple(i // 2 for i in range(20)))
        variants.append((5, package.prepare_package_preview(
            temporal_policy, **options, temporal_policy=temporal,
            sample_sources=("manual_keyboard",) * 20, temporal_indices=tuple(range(20)),
        ).data))
        feature = visual.VisualFeature(
            luma_grid=(128,) * visual.LUMA_VALUE_COUNT,
            chroma_grid=(85,) * visual.CHROMA_VALUE_COUNT, aspect_ratio_milli=1000,
            mean_luminance_q255=128, contrast_q255=32, pillow_version=None,
        )
        def example(action):
            return visual.VisualExample(example_id=1, feature=feature, label_id=1,
                confirmed_label="synthetic", relative_time_ms=0, segment_id=1,
                action=action, normalized_region=(0.1, 0.1, 0.9, 0.9), input_source="keyboard")

        variants.append((6, package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="unknown", sample_sources=(),
            visual_examples=(example(-0.5),),
        ).data))
        from dataclasses import replace
        second = replace(example(0.5), feature=replace(feature, pillow_version="12.0.0"))
        variants.append((7, package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="unknown", sample_sources=(),
            visual_projects=((example(-0.5),), (second,)),
        ).data))
        for version, data in variants:
            with self.subTest(version=version):
                path = self.root / f"check{version}.zip"
                path.write_bytes(data)
                digest = hashlib.sha256(data).hexdigest()
                status, out, err = self.invoke("--verify-learning-zip", path, "--sha256", digest.upper())
                if status:
                    self.module.verify_learning_zip(path, digest)
                result = json.loads(out)
                self.assertEqual((status, err, result["version"], result["sha256"],
                                  result["size_bytes"]), (0, "", version, digest, len(data)))
                self.assertNotIn("synthetic", out)
                self.assertNotIn(str(path), out)
                self.assertEqual(self.invoke("--verify-learning-zip", path, "--sha256", "0" * 64)[0], 1)
                self.assertEqual(path.read_bytes(), data)

    def test_v8_learning_check_reports_full_archive_without_review_values(self):
        import hashlib
        from dataclasses import replace
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        policy = package.PlayStyle()
        for i in range(20):
            policy.record(i / 32, -50 if i < 10 else 50, 5, -1 if i < 10 else 1)
        self.assertTrue(policy.train())
        sources = ("manual_keyboard",) * 19 + ("reviewed_ai_annotation",)
        examples = list(examples_from_rows(policy.trained_samples(), sources))
        examples[0] = replace(examples[0], round_completed=False)
        examples[-1] = replace(examples[-1], ai_mode="cloud")
        base = package.prepare_package_preview(
            policy, source_category="mixed", consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        plan = package.prepare_review_provenance_preview(base, examples)
        self.target.write_bytes(plan.data)
        status, out, err = self.invoke("--verify-learning-zip", self.target, "--sha256", plan.sha256)
        self.assertEqual((status, err), (0, ""))
        result = json.loads(out)
        self.assertEqual((result["version"], result["demonstration_count"]), (8, 20))
        self.assertEqual(result["sha256"], hashlib.sha256(plan.data).hexdigest())
        self.assertNotIn("cloud", out)
        self.assertNotIn(str(self.target), out)
        self.assertEqual(self.target.read_bytes(), plan.data)

    def test_single_bounded_read_and_short_read_rejected(self):
        from unittest.mock import patch
        from shadowplayer_worker.learning import learning_package

        self.target.write_bytes(b"synthetic")
        original = self.module._open_checked
        reads = []

        class Reader:
            def __init__(self, stream):
                self.stream = stream
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
            def fileno(self):
                return self.stream.fileno()
            def read(self, size):
                reads.append(size)
                return self.stream.read(size)[:-1]

        with patch.object(self.module, "_open_checked", side_effect=lambda *a: Reader(original(*a))) as opened:
            with patch.object(learning_package, "load_learning_project_bytes") as loaded:
                self.assertEqual(self.invoke("--verify-learning-zip", self.target)[0], 1)
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(reads, [learning_package.LEARNING_BUNDLE_LIMIT + 1])
        loaded.assert_not_called()

    def test_uncached_stat_matches_open_handle(self):
        import os

        for index in range(20):
            path = self.root / f"identity-{index}.bin"
            path.write_bytes(b"synthetic")
            details = os.lstat(path)
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
            try:
                self.assertEqual(self.module._identity(details),
                                 self.module._identity(os.fstat(fd)))
            finally:
                os.close(fd)

    def test_reparse_and_nonlocal_paths_are_rejected(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        sample = self.source / "one" / "two" / "sample.txt"
        lstat = self.module.os.lstat

        def reparse(path, *args, **kwargs):
            details = lstat(path, *args, **kwargs)
            if Path(path) == sample:
                return SimpleNamespace(
                    st_mode=details.st_mode, st_ino=details.st_ino,
                    st_nlink=details.st_nlink, st_file_attributes=0x400,
                )
            return details

        with patch.object(self.module.os, "lstat", side_effect=reparse):
            self.assertEqual(self.invoke("--export", self.target, self.source)[0], 1)
            self.assertFalse(self.module.verify_archive(sample))
            self.assertEqual(self.invoke("--verify-learning-zip", sample)[0], 1)
        self.assertFalse(self.target.exists())
        if self.module.os.name == "nt":
            with self.assertRaises(OSError):
                self.module._local_path(r"\\synthetic-server\share\sample.zip")


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode
# Signature: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
