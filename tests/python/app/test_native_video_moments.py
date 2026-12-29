"""Synthetic checks for local video moment projection and input timing.

OpenAI-Codex_MomentsCoreX
"""
from pathlib import Path
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.native_video_moments import align_input, annotation_window, available_moments
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
from shadowplayer_worker.workspace.video_evidence import AuthorizedScope, Evidence, EvidenceBook


class MomentsTests(unittest.TestCase):
    def setUp(self):
        self.book = EvidenceBook()
        self.scope = AuthorizedScope("scope", "clip", "grant", 0, 5000, (0, 0, 100, 100))
        self.book.add_scope(self.scope)
        self.clip = {"id": "clip", "sha256": "a" * 64, "start": 0, "end": 5000,
                     "area": {"scope_id": "scope", "authorization_id": "grant",
                              "rect": [0, 0, 100, 100]}, "masks": []}
        self.features = []
        for eid, at, start, end in (("first", 1000, 0, 2001), ("old", 3000, 3000, 3001)):
            self.book.add_evidence(Evidence(eid, "scope", start, end))
            frame = Frame(at, (0,) * 64, 500, -2, 3)
            self.features.append(FeatureEvidence(eid, "clip", "a" * 64, "scope", (), frame))

    def moments(self, **changes):
        args = dict(book=self.book, clip=self.clip, scope=self.scope, features=tuple(self.features),
                    authorization_id="grant", locally_verified=lambda f: True)
        args.update(changes)
        return available_moments(**args)

    def test_windows_and_legacy_intervals(self):
        self.assertEqual(annotation_window(1000, 0, 5000), (0, 2001))
        self.assertEqual(annotation_window(4999, 0, 5000), (3999, 5000))
        self.assertEqual(annotation_window(0, 0, 1), (0, 1))
        with self.assertRaises(ValueError):
            annotation_window(5000, 0, 5000)
        with self.assertRaises(ValueError):
            annotation_window(True, 0, 5000)
        rows = self.moments(features=tuple(reversed(self.features)))
        self.assertEqual([r["frame_ms"] for r in rows], [1000, 3000])
        self.assertEqual((rows[1]["start_ms"], rows[1]["end_ms"]), (3000, 3001))
        self.assertEqual((rows[0]["change_milli"], rows[0]["dx"], rows[0]["dy"]), (500, -2, 3))

    def test_requires_live_matching_scope_source_masks_and_local_proof(self):
        self.assertEqual(self.moments(authorization_id=None), [])
        self.assertEqual(self.moments(authorization_id="other"), [])
        self.assertEqual(self.moments(scope=None), [])
        self.assertEqual(self.moments(locally_verified=lambda f: False), [])
        self.assertEqual(self.moments(clip={**self.clip, "sha256": "b" * 64}), [])
        self.assertEqual(self.moments(clip={**self.clip, "masks": [[1, 1, 2, 2]]}), [])
        self.assertEqual(self.moments(clip={**self.clip, "id": "other"}), [])
        self.assertEqual(self.moments(features=(replace(self.features[0], scope_id="other"),)), [])
        with self.assertRaises(ValueError):
            self.moments(features=(self.features[0], self.features[0]))

    def test_input_time_is_separate_and_bounded(self):
        self.assertEqual(align_input(1000, 0, 2001, ""), 1000)
        self.assertEqual(align_input(1000, 0, 2001, "0"), 0)
        self.assertEqual(align_input(1000, 0, 2001, "0:00:02.000"), 2000)
        self.assertEqual(align_input(1000, 0, 2001, "", correction=True, previous_input_ms=0), 0)
        self.assertEqual(align_input(1000, 0, 2001, "2000", correction=True, previous_input_ms=900), 2000)
        for value in ("2001", "-1", "+1", "１", " ", "0:00:60", 0, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                align_input(1000, 0, 2001, value)
        for previous in (None, True, 2001):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                align_input(1000, 0, 2001, "", correction=True, previous_input_ms=previous)
        with self.assertRaises(ValueError):
            align_input(3000, 3000, 3001, "2999")


if __name__ == "__main__":
    unittest.main()
