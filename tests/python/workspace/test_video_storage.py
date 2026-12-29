"""Synthetic checks for video storage plans. No files are opened or removed."""

# OpenAI-Codex_SourceCode01

from dataclasses import replace
import unittest
import warnings

from shadowplayer_worker.workspace.video_storage import (
    Approval, FileEvidence, ResultReceipt, VideoReference, confirmations_valid,
    plan_removal, result_available, space_usage,
)


def file(path="/videos/a.mp4", inode=1, size=100, platform="posix"):
    return FileEvidence(path, 4, inode, size, "a" * 64, 1, True, False, platform)


def receipt():
    return ResultReceipt(file("/results/model.sqlite3", 9, 25), "a" * 64, True, True, True,
                         "sqlite", "b" * 32, 1, "a", "a" * 64, "supported", 2)


class VideoStorageTests(unittest.TestCase):
    def test_shared_space_counts_each_identity_once(self):
        source = file()
        cache = file("/cache/a", 2, 30)
        refs = (VideoReference("a", source, cache), VideoReference("b", source, cache),
                VideoReference("c", file("/videos/c", 3, 70)))
        usage = space_usage(refs)
        self.assertEqual((usage.references, usage.unique_sources, usage.source_bytes,
                          usage.cache_bytes, usage.shared_sources), (3, 2, 170, 30, 1))
        unlink = plan_removal(refs, "a", "unlink_reference")
        self.assertEqual((unlink.blockers, unlink.reclaim_upper_bound), ((), 0))
        cache_plan = plan_removal(refs, "a", "clear_cache")
        self.assertIn("shared_file", cache_plan.blockers)
        source_plan = plan_removal(refs, "a", "delete_source", receipt())
        self.assertEqual(source_plan.affected_references, ("a", "b"))
        self.assertIn("shared_file", source_plan.blockers)
        self.assertEqual(source_plan.reclaim_upper_bound, 0)

    def test_delete_requires_independent_verified_readback(self):
        source = file()
        refs = (VideoReference("a", source),)
        good = receipt()
        for bad in (None, replace(good, file=source),
                    replace(good, file=replace(good.file, inode=source.inode)),
                    replace(good, file=replace(good.file, path=source.path)),
                    replace(good, expected_digest="b" * 64),
                    replace(good, reloaded=False), replace(good, export_checked=False),
                    replace(good, prediction_checked=False),
                     replace(good, storage_kind="memory"), replace(good, source_reference_id="other"),
                     replace(good, source_digest="b" * 64), replace(good, prediction_support=0),
                     replace(good, prediction_support=True), replace(good, prediction_label=""),
                     replace(good, revision=0), replace(good, result_id="invalid"),
                    replace(good, file=replace(good.file, reparse=True))):
            with self.subTest(receipt=bad):
                plan = plan_removal(refs, "a", "delete_source", bad)
                self.assertIn("independent_result_unverified", plan.blockers)
                self.assertFalse(confirmations_valid(plan))
        plan = plan_removal(refs, "a", "delete_source", good)
        self.assertEqual(plan.blockers, ())
        self.assertEqual(plan.reclaim_upper_bound, 100)

    def test_result_readback_does_not_require_source(self):
        self.assertTrue(result_available(receipt()))
        self.assertTrue(result_available(receipt(), file()))
        self.assertFalse(result_available(replace(receipt(), prediction_checked=False)))
        self.assertFalse(result_available(replace(receipt(), file=file()), file()))

    def test_delete_confirmations_are_ordered_and_bound_to_evidence(self):
        refs = (VideoReference("a", file()),)
        plan = plan_removal(refs, "a", "delete_source", receipt())
        first = Approval(plan.plan_id, "review", True)
        second = Approval(plan.plan_id, "delete_source", True)
        self.assertFalse(confirmations_valid(plan))
        self.assertFalse(confirmations_valid(plan, (first,)))
        self.assertFalse(confirmations_valid(plan, (second, first)))
        self.assertFalse(confirmations_valid(plan, (first, replace(second, confirmed=False))))
        self.assertFalse(confirmations_valid(plan, (first, replace(second, confirmed=1))))
        self.assertTrue(confirmations_valid(plan, (first, second)))
        changed = plan_removal((VideoReference("a", replace(file(), digest="b" * 64)),),
                               "a", "delete_source", receipt())
        self.assertFalse(confirmations_valid(changed, (first, second)))

    def test_non_deletion_actions_and_hard_links(self):
        refs = (VideoReference("a", replace(file(), links=2)),)
        plan = plan_removal(refs, "a", "delete_source", receipt())
        self.assertIn("additional_links", plan.blockers)
        self.assertFalse(confirmations_valid(plan, (Approval(plan.plan_id, "review", True),
                                                  Approval(plan.plan_id, "delete_source", True))))
        self.assertEqual(plan_removal(refs, "a", "clear_cache").blockers, ())
        unlink = plan_removal(refs, "a", "unlink_reference")
        self.assertTrue(confirmations_valid(unlink, (Approval(unlink.plan_id, "confirm", True),)))
        self.assertEqual(unlink.reclaim_upper_bound, 0)

    def test_reject_changed_or_unverified_inventory(self):
        source = file()
        for invalid in (replace(source, inode=0), replace(source, size=True),
                        replace(source, digest="bad"), replace(source, regular=False),
                        replace(source, reparse=True), replace(source, links=0),
                        replace(source, path="/videos/../a"), replace(source, path="relative")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                space_usage((VideoReference("a", invalid),))
        with self.assertRaisesRegex(ValueError, "path_identity_changed"):
            space_usage((VideoReference("a", source), VideoReference("b", replace(source, inode=2))))
        with self.assertRaisesRegex(ValueError, "file_evidence_changed"):
            space_usage((VideoReference("a", source), VideoReference("b", replace(source, size=101))))
        with self.assertRaisesRegex(ValueError, "cache_is_source"):
            space_usage((VideoReference("a", source, source),))
        with self.assertRaisesRegex(ValueError, "invalid_reference"):
            space_usage((VideoReference("a", source), VideoReference("a", source)))
        with self.assertRaisesRegex(ValueError, "unknown_reference"):
            plan_removal((), "a", "delete_source")

    # OpenAI-Codex_VideoPathsAO
    def test_windows_components_without_deprecation(self):
        from shadowplayer_worker.workspace import video_storage as storage
        from unittest.mock import patch

        good = ("Videos", "clip.mp4", "COM10.txt", "ordinary.name")
        bad = ("CON", "con.mp4", "NUL.txt", "COM1.mp4", "LPT².txt", "CONIN$",
               "CONOUT$.txt", "aux .mp4", "tail.", "tail ", "bad:stream",
               "bad|name", "bad?name", "bad\x01name", ".", "..")
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            for fallback in (False, True):
                native = getattr(storage.ntpath, "isreserved", None)
                if not fallback and native is None:
                    continue
                with patch.object(storage.ntpath, "isreserved", None if fallback else native, create=True):
                    for name in good:
                        with self.subTest(name=name, fallback=fallback):
                            self.assertTrue(storage.windows_component_valid(name))
                    for name in bad:
                        with self.subTest(name=name, fallback=fallback):
                            self.assertFalse(storage.windows_component_valid(name))
            source = file(r"C:\Videos\Nested\clip.mp4", platform="windows")
            self.assertEqual(space_usage((VideoReference("a", source),)).unique_sources, 1)
            for name in bad:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    space_usage((VideoReference("a", replace(source, path="C:\\Videos\\" + name)),))

    def test_windows_paths_and_aliases(self):
        source = file(r"C:\Videos\clip.mp4", platform="windows")
        alias = replace(source, path=r"c:\videos\CLIP.mp4")
        self.assertEqual(space_usage((VideoReference("a", source),
                                      VideoReference("b", alias))).unique_sources, 1)
        for path in (r"C:clip.mp4", r"C:\Videos\..\clip.mp4", r"C:\Videos\clip:stream",
                     r"\\server\share\clip", r"C:\Videos\CON"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                space_usage((VideoReference("a", replace(source, path=path)),))

if __name__ == "__main__":
    unittest.main()
