"""Synthetic checks for local video learning and review provenance.

OpenAI-Codex_SourceCode02
"""
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import unittest

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, SourcePrediction, VideoModel, _visible_cells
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

    def test_empty_and_identical_merges_preserve_interleaved_reviews(self):
        # OpenAI-Codex_ReviewOrderAN: Preserve imported review order and bytes.
        a = self.add(1, decision=None)
        b = self.add(2, decision=None)
        c = self.add(3, label="right", decision=None)
        self.book.review("p2", "human", "confirm", 3000)
        self.book.review("p1", "human", "confirm", 3001)
        self.book.review("p1", "human", "correct", 3002, InputLink("right", "object", 100))
        self.book.review("p2", "human", "reject", 3003)
        self.book.review("p3", "human", "confirm", 3004)
        model = VideoModel(self.book, (a, b, c))
        original = model.to_bytes()
        imported = VideoModel.from_bytes(original, trusted_reviews=True)
        empty = VideoModel(EvidenceBook(), ())
        expected = model.predict(self.query(), self.scope, self.masks)
        self.assertEqual((expected.status, expected.label, expected.support),
                         ("predicted", ("right", "object", None), 2))
        for merged in (empty.merge(model), model.merge(empty), model.merge(imported),
                       imported.merge(model), empty.merge(empty).merge(imported).merge(imported)):
            self.assertEqual(merged.to_bytes(), original)
            self.assertEqual(hashlib.sha256(merged.to_bytes()).digest(), hashlib.sha256(original).digest())
            self.assertEqual(merged.predict(self.query(), self.scope, self.masks), expected)
        # The returned model owns its own book even on the empty fast path.
        copied = empty.merge(model)
        copied._book.review("p1", "human", "reject", 4000)
        self.assertEqual(model.to_bytes(), original)

    def test_merge_fast_paths_do_not_hide_conflicts(self):
        a = self.add(1, decision=None)
        b = self.add(2, decision=None)
        self.book.review("p1", "human", "confirm", 3000)
        other = EvidenceBook.from_json(self.book.to_json())
        self.book.review("p2", "human", "confirm", 3001)
        other.review("p2", "human", "reject", 3002)
        left, right = VideoModel(self.book, (a, b)), VideoModel(other, (a, b))
        for first, second in ((left, right), (right, left)):
            with self.assertRaisesRegex(ValueError, "review_conflict"):
                first.merge(second)
        altered = replace(a, frame=replace(a.frame, luma=(31,) * 64))
        with self.assertRaisesRegex(ValueError, "feature_conflict"):
            VideoModel(EvidenceBook(), ()).merge(left).merge(VideoModel(self.book, (altered,)))
        scope_only = EvidenceBook()
        scope_only.add_scope(replace(self.scope, rect=(0, 0, 80, 80)))
        with self.assertRaisesRegex(ValueError, "identity_conflict"):
            VideoModel(scope_only, ()).merge(left)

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


# OpenAI-Codex_CrossSourceAB: All media identities and reviews below are synthetic.
class CrossSourcePredictionTests(unittest.TestCase):
    def setUp(self):
        self.reset_book()

    def reset_book(self):
        self.book = EvidenceBook()
        self.features = []

    def add_source(self, tag, sha, at, *, offset=10, binding="move", brightness=30,
                   rect=(0, 0, 100, 100), masks=((0, 0, 10, 10),),
                   window=(0, 4000), review="confirm"):
        clip, scope_id, evidence_id, proposal_id = ("clip" + tag, "scope" + tag,
                                                    "e" + tag, "p" + tag)
        scope = AuthorizedScope(scope_id, clip, "auth" + tag, 0, 4000, rect)
        self.book.add_scope(scope)
        self.book.add_evidence(Evidence(evidence_id, scope_id, *window))
        link = InputLink(binding, "object", at + offset)
        self.book.add_proposal(Proposal(proposal_id, evidence_id, "model", link))
        if review is not None:
            self.book.review(proposal_id, "human", review, 5000 + len(self.features))
        feature = FeatureEvidence(evidence_id, clip, sha * 64, scope_id, masks,
                                  Frame(at, (brightness,) * 64, 10, None, None))
        self.features.append(feature)
        return feature

    def model(self):
        return VideoModel(self.book, tuple(self.features))

    def target(self, **kwargs):
        return self.add_source("target", "a", 500, offset=0, review=None, **kwargs)

    def test_only_paired_target_ids_are_accepted(self):
        self.target()
        model = VideoModel(self.book, ())
        for value in (None, 1, True, [], "missing", "etarget"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                model.predict_other_sources(value)
        paired = self.model()
        for value in (None, 1, True, [], "missing", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                paired.predict_other_sources(value)
        result = paired.predict_other_sources("etarget")
        self.assertEqual(result, SourcePrediction("insufficient", None, 0, None))
        with self.assertRaises(FrozenInstanceError):
            result.sources = 5

    def test_target_aliases_and_adjacent_frames_cannot_supply_votes(self):
        self.target()
        self.add_source("own", "a", 600, binding="other")
        self.add_source("b1", "b", 100)
        self.add_source("b_alias", "b", 100)
        self.add_source("b2", "b", 101)
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("insufficient", None, 1, None))
        self.add_source("c", "c", 200)
        result = self.model().predict_other_sources("etarget")
        self.assertEqual(result, SourcePrediction("predicted", ("move", "object", None), 2, None))

    def test_target_review_never_changes_the_suggestion(self):
        self.target()
        self.add_source("b", "b", 100)
        self.add_source("c", "c", 200)
        expected = self.model().predict_other_sources("etarget")
        self.assertEqual(expected.status, "predicted")
        self.book.review("ptarget", "human", "confirm", 6000)
        self.book.review("ptarget", "human", "correct", 6001, InputLink("other", "object", 520))
        self.assertEqual(self.model().predict_other_sources("etarget"), expected)
        self.book.review("ptarget", "human", "reject", 6002)
        self.assertEqual(self.model().predict_other_sources("etarget"), expected)

    def test_latest_reviews_and_same_position_disagreement(self):
        self.target()
        self.add_source("b", "b", 100)
        self.add_source("c", "c", 200)
        self.assertEqual(self.model().predict_other_sources("etarget").status, "predicted")
        self.book.review("pc", "human", "correct", 6000, InputLink("other", "object", 210))
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("conflict", None, 2, None))
        self.book.review("pc", "human", "reject", 6001)
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("insufficient", None, 1, None))
        self.add_source("b_disagrees", "b", 100, binding="other")
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("conflict", None, 1, None))
        self.book.review("pb_disagrees", "human", "reject", 6002)
        self.assertEqual(self.model().predict_other_sources("etarget").status, "insufficient")

    def test_geometry_masks_distance_and_margin(self):
        self.target()
        self.add_source("region", "b", 100, rect=(0, 0, 80, 80))
        self.add_source("mask", "c", 200, masks=())
        self.assertEqual(self.model().predict_other_sources("etarget").status, "insufficient")
        self.add_source("far", "d", 300, brightness=250)
        self.assertEqual(self.model().predict_other_sources("etarget").status, "unfamiliar")
        self.add_source("near1", "e", 100)
        self.add_source("near2", "f", 200)
        # This different label is within the absolute limit but outside the margin.
        # OpenAI-Codex_SourceFixtureAC: Use a distinct hexadecimal media identity.
        self.add_source("outside_margin", "7", 300, brightness=50, binding="other")
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("predicted", ("move", "object", None), 2, 10))

    def set_grid(self, feature, luma):
        index = self.features.index(feature)
        self.features[index] = replace(feature, frame=replace(feature.frame, luma=tuple(luma)))

    def test_fully_masked_target_has_no_visible_support(self):
        masks = ((0, 0, 100, 100),)
        self.target(masks=masks, brightness=0)
        self.add_source("b", "b", 100, masks=masks, brightness=0)
        self.add_source("c", "c", 200, masks=masks, brightness=0)
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("insufficient", None, 0, None))

    def test_masked_cells_cannot_dilute_a_visible_difference(self):
        masks = ((0, 0, 88, 100),)
        target = self.target(masks=masks)
        b = self.add_source("b", "b", 100, masks=masks)
        c = self.add_source("c", "c", 200, masks=masks)
        self.set_grid(target, [30 if i % 8 == 7 else 0 for i in range(64)])
        for feature in (b, c):
            self.set_grid(feature, [230 if i % 8 == 7 else 0 for i in range(64)])
        model = self.model()
        # The original predictor remains unchanged, including its full-grid score.
        legacy = model.predict(self.features[0].frame, self.book.get_scope(target.scope_id), masks)
        self.assertEqual(legacy.status, "predicted")
        self.assertEqual(model.predict_other_sources("etarget"),
                         SourcePrediction("unfamiliar", None, 0, None))

    def test_visible_cells_use_absolute_half_open_ceil_boundaries(self):
        rect = (11, 17, 10, 9)
        self.assertEqual(_visible_cells(rect, ((12, 18, 1, 1), (20, 25, 1, 1))),
                         tuple(i for i in range(64) if i not in (0, 63)))
        self.assertEqual(_visible_cells((11, 17, 3, 2), ((12, 18, 1, 1),)),
                         (0, 2, 5, 32, 37))
        self.assertEqual(_visible_cells(rect, ()), tuple(range(64)))

    def test_unmasked_distance_and_original_rejection_are_preserved(self):
        target = self.target(masks=())
        self.add_source("b", "b", 100, masks=(), brightness=31)
        self.add_source("c", "c", 200, masks=(), brightness=31)
        model = self.model()
        legacy = model.predict(target.frame, self.book.get_scope(target.scope_id), ())
        independent = model.predict_other_sources("etarget")
        self.assertEqual((independent.status, independent.label, independent.sources),
                         (legacy.status, legacy.label, legacy.support))

        self.reset_book()
        masks = ((0, 0, 88, 100),)
        target = self.target(masks=masks)
        b = self.add_source("b", "b", 100, masks=masks)
        c = self.add_source("c", "c", 200, masks=masks)
        self.set_grid(target, [0] * 64)
        # Even matching visible cells cannot override an original rejection.
        for feature in (b, c):
            self.set_grid(feature, [0 if i % 8 == 7 else 255 for i in range(64)])
        self.assertEqual(self.model().predict_other_sources("etarget"),
                         SourcePrediction("unfamiliar", None, 0, None))

    def test_signed_offsets_use_the_lower_observed_median(self):
        for first, second, expected in ((10, 30, 10), (-30, -10, -30)):
            with self.subTest(first=first, second=second):
                self.reset_book()
                self.target()
                self.add_source("b", "b", 100, offset=first)
                self.add_source("c", "c", 200, offset=second)
                self.assertEqual(self.model().predict_other_sources("etarget").offset_ms, expected)

    def test_ambiguous_default_and_out_of_window_offsets_abstain(self):
        cases = (
            (0, 0, (0, 4000)), (0, 20, (0, 4000)),
            (-10, 10, (0, 4000)), (10, 61, (0, 4000)),
            (20, 20, (480, 520)), (-20, -20, (481, 520)),
        )
        for first, second, window in cases:
            with self.subTest(first=first, second=second, window=window):
                self.reset_book()
                self.target(window=window)
                self.add_source("b", "b", 100, offset=first)
                self.add_source("c", "c", 200, offset=second)
                result = self.model().predict_other_sources("etarget")
                self.assertEqual(result.status, "predicted")
                self.assertIsNone(result.offset_ms)
        self.reset_book()
        self.target()
        self.add_source("b", "b", 1000, offset=1001)
        self.add_source("c", "c", 1200, offset=1001)
        self.assertIsNone(self.model().predict_other_sources("etarget").offset_ms)

    def test_zero_timestamp_and_offset_limits_are_not_assumed(self):
        self.target()
        self.add_source("b", "b", 100, offset=-100)
        self.add_source("c", "c", 200, offset=-100)
        self.assertIsNone(self.model().predict_other_sources("etarget").offset_ms)
        for first, second, expected in ((10, 60, 10), (1000, 1000, 1000),
                                        (1001, 1001, None)):
            with self.subTest(first=first, second=second):
                self.reset_book()
                self.target()
                self.add_source("b", "b", 1000, offset=first)
                self.add_source("c", "c", 1200, offset=second)
                self.assertEqual(self.model().predict_other_sources("etarget").offset_ms, expected)

    def test_offset_respects_half_open_window_and_requires_a_binding(self):
        self.target(window=(480, 520))
        self.add_source("b", "b", 100, offset=-20)
        self.add_source("c", "c", 200, offset=-20)
        self.assertEqual(self.model().predict_other_sources("etarget").offset_ms, -20)
        self.book.review("pb", "human", "correct", 6000, InputLink(None, "object", 80))
        self.book.review("pc", "human", "correct", 6001, InputLink(None, "object", 180))
        result = self.model().predict_other_sources("etarget")
        self.assertEqual(result, SourcePrediction("predicted", (None, "object", None), 2, None))

    def test_each_source_uses_one_unambiguous_nearest_timestamp(self):
        self.target()
        self.add_source("b_far", "b", 100, offset=-10, brightness=31)
        self.add_source("b_near", "b", 200, offset=10)
        self.add_source("c", "c", 300, offset=20)
        self.assertEqual(self.model().predict_other_sources("etarget").offset_ms, 10)
        self.add_source("b_same_frame", "b", 200, offset=30)
        result = self.model().predict_other_sources("etarget")
        self.assertEqual(result.status, "predicted")
        self.assertIsNone(result.offset_ms)
        self.book.review("pb_same_frame", "human", "reject", 6000)
        self.add_source("b_tied", "b", 201, offset=10)
        self.assertIsNone(self.model().predict_other_sources("etarget").offset_ms)

    def test_archive_roundtrip_keeps_results_and_requires_trusted_reviews(self):
        self.target()
        self.add_source("b", "b", 100, offset=-10)
        self.add_source("c", "c", 200, offset=-20)
        model = self.model()
        expected = model.predict_other_sources("etarget")
        data = model.to_bytes()
        with self.assertRaisesRegex(ValueError, "untrusted_reviews"):
            VideoModel.from_bytes(data)
        restored = VideoModel.from_bytes(data, trusted_reviews=True)
        self.assertEqual(restored.predict_other_sources("etarget"), expected)
        self.assertEqual(restored.to_bytes(), data)


if __name__ == "__main__":
    unittest.main()
