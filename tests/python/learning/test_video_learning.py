"""Synthetic checks for local video learning and review provenance.

OpenAI-Codex_SourceCode02
"""
import json
import unittest

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, VideoModel
from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
)


class VideoLearningTests(unittest.TestCase):
    def setUp(self):
        self.scope = AuthorizedScope("scope", "clip", "authorization", 0, 1000, (0, 0, 100, 100))
        self.masks = ((0, 0, 10, 10),)
        self.book = EvidenceBook()
        self.book.add_scope(self.scope)

    def add(self, n, brightness=30, label="left", decision="confirm"):
        evidence_id = f"e{n}"
        proposal_id = f"p{n}"
        at = n * 100
        link = InputLink(label, "object", at)
        self.book.add_evidence(Evidence(evidence_id, "scope", at, at + 50, (link,)))
        self.book.add_proposal(Proposal(proposal_id, evidence_id, "proposal_model", link))
        if decision is not None:
            self.book.review(proposal_id, "human", decision, 2000 + n)
        return FeatureEvidence(evidence_id, "clip", "a" * 64, "scope", self.masks,
                               Frame(at, (brightness,) * 64, 10, None, None))

    def query(self, brightness=30):
        return Frame(900, (brightness,) * 64, 10, None, None)

    def test_only_latest_human_review_is_a_label(self):
        first = self.add(1)
        second = self.add(2, decision=None)
        model = VideoModel(self.book, (first, second))
        self.assertEqual(model.predict(self.query(), self.scope, self.masks).status, "insufficient")
        self.book.review("p2", "human", "correct", 3000, InputLink("right", "object", 200))
        corrected = VideoModel(self.book, (first, second))
        self.assertEqual(corrected.predict(self.query(), self.scope, self.masks).status, "conflict")
        self.book.review("p1", "human", "reject", 3001)
        self.assertEqual(VideoModel(self.book, (first, second)).predict(
            self.query(), self.scope, self.masks).status, "insufficient")
        # Existing models keep their original review snapshot.
        self.assertEqual(model.predict(self.query(), self.scope, self.masks).status, "insufficient")

    def test_portable_model_predicts_without_original_clip_or_book(self):
        features = (self.add(1), self.add(2))
        model = VideoModel(self.book, features)
        expected = model.predict(self.query(), self.scope, self.masks)
        self.assertEqual((expected.status, expected.label, expected.support),
                         ("predicted", ("left", "object", None), 2))
        data = model.to_bytes()
        del model, features
        self.book = EvidenceBook()
        restored = VideoModel.from_bytes(data, trusted_reviews=True)
        self.assertEqual(restored.predict(self.query(), self.scope, self.masks), expected)
        self.assertEqual(restored.to_bytes(), data)
        self.assertEqual(restored.predict(self.query(250), self.scope, self.masks).status, "unfamiliar")
        self.assertEqual(restored.predict(self.query(), self.scope, ()).status, "insufficient")
        with self.assertRaises(ValueError):
            VideoModel.from_bytes(data)

    def test_merge_deduplicates_and_preserves_corrections(self):
        a = self.add(1)
        b = self.add(2)
        original = VideoModel(self.book, (a, b))
        self.book.review("p1", "human", "correct", 4000, InputLink("right", "object", 100))
        self.book.review("p2", "human", "correct", 4001, InputLink("right", "object", 200))
        updated = VideoModel(self.book, (a, b))
        merged = original.merge(updated).merge(updated)
        answer = merged.predict(self.query(), self.scope, self.masks)
        self.assertEqual((answer.status, answer.label, answer.support),
                         ("predicted", ("right", "object", None), 2))
        restored = VideoModel.from_bytes(merged.to_bytes(), trusted_reviews=True)
        self.assertEqual(restored.predict(self.query(), self.scope, self.masks), answer)
        self.assertIn(b'"correct"', merged.to_bytes())
        divergent = EvidenceBook.from_json(self.book.to_json())
        divergent.review("p1", "human", "reject", 5000)
        self.book.review("p1", "human", "confirm", 5001)
        with self.assertRaisesRegex(ValueError, "review_conflict"):
            VideoModel(self.book, (a, b)).merge(VideoModel(divergent, (a, b)))

    def test_duplicate_frame_is_not_independent_support(self):
        a = self.add(1)
        self.book.add_proposal(Proposal("p_other", "e1", "proposal_model", InputLink("left", "object", 100)))
        self.book.review("p_other", "human", "confirm", 5000)
        model = VideoModel(self.book, (a, a))
        self.assertEqual(model.predict(self.query(), self.scope, self.masks).status, "insufficient")
        self.assertEqual(model.merge(model).to_bytes(), model.merge(model).merge(model).to_bytes())

    def test_media_identity_deduplicates_aliases_and_imports(self):
        book = EvidenceBook()
        features = []
        for i, (clip, digest, at, rect, label) in enumerate((
            ("clip_a", "a" * 64, 100, (0, 0, 100, 100), "left"),
            ("alias", "a" * 64, 100, (0, 0, 100, 100), "left"),
            ("other_region", "a" * 64, 100, (0, 0, 80, 80), "right"),
            ("other_media", "b" * 64, 100, (0, 0, 100, 100), "left"),
            ("later", "a" * 64, 200, (0, 0, 100, 100), "left"),
        )):
            scope = AuthorizedScope(f"scope{i}", clip, f"auth{i}", 0, 1000, rect)
            book.add_scope(scope)
            link = InputLink(label, "object", at)
            book.add_evidence(Evidence(f"ev{i}", scope.id, at, at + 1))
            book.add_proposal(Proposal(f"prop{i}", f"ev{i}", "model", link))
            book.review(f"prop{i}", "human", "confirm", 2000 + i)
            features.append(FeatureEvidence(f"ev{i}", clip, digest, scope.id, (),
                                            Frame(at, (30,) * 64, 10, None, None)))
        scope = book.get_scope("scope0")
        query = Frame(900, (30,) * 64, 10, None, None)
        alias = VideoModel(book, tuple(features[:2]))
        self.assertEqual(alias.predict(query, scope, ()).status, "insufficient")
        imported = VideoModel.from_bytes(alias.to_bytes(), trusted_reviews=True)
        self.assertEqual(alias.merge(imported).predict(query, scope, ()).support, 1)
        conflicting = VideoModel(book, tuple(features[:3]))
        self.assertEqual(conflicting.predict(query, scope, ()).status, "conflict")
        # Add another frame so the conflicting source is eligible for a vote.
        conflicting = conflicting.merge(VideoModel(book, (features[4],)))
        self.assertEqual(conflicting.predict(query, scope, ()).status, "conflict")
        independent = VideoModel(book, (features[0], features[3]))
        self.assertEqual(independent.predict(query, scope, ()).support, 2)
        distinct_time = VideoModel(book, (features[0], features[4]))
        self.assertEqual(distinct_time.predict(query, scope, ()).status, "predicted")

    def test_reject_invalid_frames_provenance_and_corrupt_bytes(self):
        feature = self.add(1)
        raw = self.query().to_dict()
        for changes in ({"luma": [0] * 63}, {"luma": [True] * 64},
                        {"change_milli": 1001}, {"dx": 3}, {"at_ms": -1},
                        {"dx": 65536, "dy": 0}, {"extra": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Frame.from_dict({**raw, **changes})
        wrong = FeatureEvidence("e1", "other_clip", "a" * 64, "scope", self.masks, feature.frame)
        with self.assertRaises(ValueError):
            VideoModel(self.book, (wrong,))
        wrong_time = FeatureEvidence("e1", "clip", "a" * 64, "scope", self.masks, self.query())
        with self.assertRaises(ValueError):
            VideoModel(self.book, (wrong_time,))
        model = VideoModel(self.book, (feature,))
        data = json.loads(model.to_bytes())
        data["body"]["features"][0]["frame"]["luma"][0] = 99
        with self.assertRaises(ValueError):
            VideoModel.from_bytes(json.dumps(data).encode(), trusted_reviews=True)
        for damaged in (b"{}", b'{"body":0,"body":1}', b"\xff"):
            with self.subTest(damaged=damaged), self.assertRaises(ValueError):
                VideoModel.from_bytes(damaged, trusted_reviews=True)


if __name__ == "__main__":
    unittest.main()
