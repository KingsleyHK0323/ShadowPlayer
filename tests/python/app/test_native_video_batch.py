"""Synthetic checks for the explicitly selected video batch contract."""

# OpenAI-Codex_VideoBatchBackend
# OpenAI-Codex_BatchLockU

from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import warnings
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
try:
    from shadowplayer_worker.app import native_video_batch as batch
    from shadowplayer_worker.workspace.video_registry import VideoUseLeases
    from shadowplayer_worker.workspace.video_storage_io import StorageError
finally:
    sys.path.pop(0)


class NativeVideoBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.leases = VideoUseLeases()
        self.paths = [self.root / "first.mp4", self.root / "second.mp4"]
        # Identical contents in separate files must remain distinct sources.
        self.data = b"\x00\x00\x00\x18ftypisomsynthetic"
        for path in self.paths:
            path.write_bytes(self.data)

    def request(self, paths=None):
        return {"clips": [{"path": str(path), "clip_sha256": sha256(self.data).hexdigest()}
                          for path in (self.paths if paths is None else paths)]}

    def checked(self, payload, **overrides):
        args = dict(start_ms=0, end_ms=120000, existing=[], use_leases=self.leases)
        args.update(overrides)
        return batch.checked_batch(payload, **args)

    def rejected(self, payload, *, stage=None, **overrides):
        with self.assertRaisesRegex(ValueError, "^invalid_batch$") as error:
            with self.checked(payload, **overrides):
                self.fail("An invalid batch must not be exposed")
        if stage is not None:
            self.assertEqual(error.exception.stage, stage)

    def test_windows_path_and_handle_clocks_are_independently_stable(self):
        fields = dict(st_dev=1, st_ino=2, st_size=20, st_nlink=1,
                      st_mtime_ns=30, st_birthtime_ns=10)
        path = SimpleNamespace(**fields, st_ctime_ns=10)
        handle = SimpleNamespace(**fields, st_ctime_ns=25)
        stamp = batch._stamp(path, windows=True)
        self.assertEqual(stamp, batch._stamp(handle, windows=True))
        self.assertTrue(batch._stable(path, stamp, 10, windows=True))
        self.assertTrue(batch._stable(handle, stamp, 25, windows=True))
        for original in (path, handle):
            for field in ("st_ctime_ns", "st_birthtime_ns", "st_mtime_ns", "st_ino",
                          "st_size", "st_nlink"):
                with self.subTest(field=field, source=original.st_ctime_ns):
                    changed = SimpleNamespace(**dict(vars(original), **{field: getattr(original, field) + 1}))
                    self.assertFalse(batch._stable(changed, stamp, original.st_ctime_ns, windows=True))
        del path.st_birthtime_ns
        with self.assertRaisesRegex(ValueError, "^invalid_batch$"):
            batch._stamp(path, windows=True)

    def test_distinct_files_same_digest_and_single_commit(self):
        commits = []
        with self.checked(self.request()) as files:
            self.assertEqual(tuple(f.path for f in files), tuple(map(str, self.paths)))
            self.assertEqual(len({(f.platform, f.device, f.inode) for f in files}), 2)
            self.assertEqual([f.digest for f in files], [sha256(self.data).hexdigest()] * 2)
            commits.append(files)
        self.assertEqual(len(commits), 1)
        self.assertEqual([p.read_bytes() for p in self.paths], [self.data] * 2)

    def test_interval_and_capacity_are_checked_before_open(self):
        with patch.object(batch, "_evidence", side_effect=AssertionError("unexpected open")):
            for start, end in ((True, 1), (0, False), (-1, 1), (1, 1), (2, 1),
                               (0, 120001), (3480001, 3600001)):
                with self.subTest(start=start, end=end):
                    self.rejected(self.request(), start_ms=start, end_ms=end)
            self.rejected(self.request(), existing=[{"path": str(self.root / "old.mp4")}] * 255)
            self.rejected(self.request(self.paths[:1]))
            self.rejected({"clips": self.request()["clips"] * 9})
            self.rejected(dict(self.request(), extra=True))
            self.rejected(self.request(), use_leases=None)

    # OpenAI-Codex_VideoPathsAO
    def test_windows_components_are_host_independent(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            self.assertEqual(batch._windows_parts(r"C:\Videos\Nested\clip.mp4"),
                             ["Videos", "Nested", "clip.mp4"])
            for name in ("CON.mp4", "nul.txt", "COM1", "LPT³.mp4", "CONIN$",
                         "bad:stream", "tail.", "tail ", "bad|name", "bad?name",
                         "bad\x01name", ".", ".."):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    batch._windows_parts("C:\\Videos\\" + name)
            for path in (r"\\server\share\clip.mp4", r"\\?\C:\clip.mp4", "C:clip.mp4"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    batch._windows_parts(path)

    def test_paths_and_digests_are_strict_before_open(self):
        bad = ("relative.mp4", "../escape.mp4", "file:///video.mp4", "//server/share/video.mp4",
               r"\\?\C:\video.mp4", str(self.root / "x.txt"),
               str(self.root) + "/../escape.mp4", str(self.root) + "/./x.mp4",
               str(self.root) + "/bad.mp4:stream", str(self.root) + "/bad\n.mp4",
               str(self.root) + "/.shadowplayer-private/x.mp4",
               str(self.root) + "/" + "界" * 1400 + ".mp4")
        with patch.object(batch, "_evidence", side_effect=AssertionError("unexpected open")):
            for path in bad:
                with self.subTest(path=path):
                    request = self.request()
                    request["clips"][1]["path"] = path
                    self.rejected(request)
            for digest in ("A" * 64, "a" * 63, "g" * 64, None, True):
                with self.subTest(digest=digest):
                    request = self.request()
                    request["clips"][1]["clip_sha256"] = digest
                    self.rejected(request)
            self.rejected(self.request([self.paths[0], self.paths[0]]))
            self.rejected(self.request(), existing=[{"path": str(self.paths[1])}])

    def test_each_source_is_hashed_once_and_uses_the_shared_lease(self):
        from shadowplayer_worker.workspace import video_storage_io

        with patch.object(video_storage_io, "_verify_fd", wraps=video_storage_io._verify_fd) as verify:
            with self.checked(self.request()) as files:
                self.assertEqual(len(files), 2)
            self.assertEqual(verify.call_count, 2)
        with self.checked(self.request()):
            with self.assertRaisesRegex(StorageError, "^source_in_use$"):
                with self.checked(self.request()):
                    self.fail("A conflicting lease must not be exposed")
        with self.checked(self.request()) as files:
            self.assertEqual(len(files), 2)

    def test_single_mode_reuses_only_the_same_source_at_a_new_interval(self):
        old = {"path": str(self.paths[0]), "sha256": sha256(self.data).hexdigest(),
               "start": 0, "end": 120000}
        one = self.request(self.paths[:1])
        self.rejected(one)
        self.rejected(self.request(), single=True)
        self.rejected(one, single=1)
        self.rejected(one, single=True, existing=[old])
        with self.checked(one, single=True, existing=[old], start_ms=120000, end_ms=240000) as files:
            self.assertEqual(len(files), 1)
        self.rejected(one, single=True, existing=[dict(old, sha256="0" * 64)],
                      start_ms=120000, end_ms=240000)
        self.rejected(self.request(), existing=[old])
        second = dict(old, start=120000, end=240000)
        self.rejected(one, single=True, existing=[old, second], start_ms=120000, end_ms=240000)
        with self.checked(one, single=True, existing=[old, second],
                          start_ms=240000, end_ms=360000) as files:
            self.assertEqual(len(files), 1)


    def test_existing_paths_are_never_opened(self):
        old = self.root / "missing.mp4"
        with self.checked(self.request(), existing=[{"path": str(old)}]) as files:
            self.assertEqual(len(files), 2)
        self.assertFalse(old.exists())

    def test_bad_digest_or_header_prevents_the_whole_batch(self):
        request = self.request()
        request["clips"][1]["clip_sha256"] = "0" * 64
        self.rejected(request, stage="open")
        self.paths[1].write_bytes(b"not a video header")
        request = self.request()
        request["clips"][1]["clip_sha256"] = sha256(self.paths[1].read_bytes()).hexdigest()
        self.rejected(request, stage="header")
        # A failed batch must release the first lease.
        self.paths[1].write_bytes(self.data)
        with self.checked(self.request()) as files:
            self.assertEqual(len(files), 2)

    def test_hard_links_and_symlinks_are_rejected(self):
        linked = self.root / "linked.mp4"
        try:
            os.link(self.paths[0], linked)
        except OSError:
            self.skipTest("Hard links unavailable on this filesystem")
        self.rejected(self.request([self.paths[0], linked]))
        linked.unlink()
        try:
            linked.symlink_to(self.paths[0])
        except OSError:
            self.skipTest("Symbolic links unavailable on this filesystem")
        self.rejected(self.request([self.paths[1], linked]))

    def test_caller_failure_propagates_and_releases_leases(self):
        with self.assertRaisesRegex(RuntimeError, "^transaction_failed$"):
            with self.checked(self.request()):
                raise RuntimeError("transaction_failed")
        with self.checked(self.request()) as files:
            self.assertEqual(len(files), 2)

    def test_replaced_earlier_file_is_rejected_before_yield(self):
        if os.name != "nt":
            # POSIX permits changing the first file while its descriptor is open.
            original_evidence = batch._evidence
            def replace(path, digest):
                file, stamp = original_evidence(path, digest)
                if path == self.paths[1]:
                    self.paths[0].write_bytes(b"changed")
                return file, stamp

            with patch.object(batch, "_evidence", side_effect=replace):
                self.rejected(self.request(), stage="recheck")
            return
        # Windows may deny writes while the verified handle is open.
        original = batch._check_opened
        def changed(file, *args):
            original(file, *args)
            if file.path == str(self.paths[0]):
                raise ValueError("synthetic_identity_change")

        with patch.object(batch, "_check_opened", side_effect=changed):
            self.rejected(self.request(), stage="recheck")
        with self.checked(self.request()) as files:
            self.assertEqual(len(files), 2)

    def test_identity_drift_after_yield_is_not_reported_as_success(self):
        original = batch._check_opened
        calls = []
        def changed(*args):
            if len(calls) == 2:
                raise ValueError("synthetic_identity_change")
            calls.append(args[0].path)
            return original(*args)

        with patch.object(batch, "_check_opened", side_effect=changed):
            with self.assertRaisesRegex(StorageError, "^registry_changed$"):
                with self.checked(self.request()) as files:
                    self.assertEqual(len(files), 2)
        with self.checked(self.request()) as files:
            self.assertEqual(len(files), 2)


if __name__ == "__main__":
    unittest.main()
