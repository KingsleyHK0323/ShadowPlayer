"""Synthetic evidence and review checks. OpenAI-Codex_Evidence57."""
# OpenAI-Codex_ManualLinkAE

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal, valid_link_id,
)


def make_book():
    book = EvidenceBook()
    book.add_scope(AuthorizedScope("scope1", "clip1", "consent1", 100, 1000, (10, 20, 320, 180)))
    observed = InputLink("binding1", None, 250, "card1")
    book.add_evidence(Evidence("e1", "scope1", 200, 500, (observed,)))
    book.add_proposal(Proposal("p1", "e1", "model1", InputLink("binding2", "object1", 260)))
    return book


class VideoEvidenceTests(unittest.TestCase):
    def test_dotted_knowledge_links_round_trip(self):
        book = make_book()
        link = InputLink("binding2", "enemy.1", 300, "card.v1")
        book.add_proposal(Proposal("p2", "e1", "model1", link))
        book.review("p2", "reviewer1", "confirm", 301)
        encoded = book.to_json()
        restored = EvidenceBook.from_json(encoded)
        self.assertEqual(restored.to_json(), encoded)
        self.assertEqual(restored.get_proposal("p2").link, link)
        self.assertEqual(restored.confirmed_truths()[0].link, link)

    def test_link_id_kinds_and_length_limits(self):
        for kind in ("binding_id", "object_id", "card_id"):
            self.assertTrue(valid_link_id(kind, "a" * 96))
            self.assertFalse(valid_link_id(kind, "a" * 97))
            for value in (None, 1, True, "", ".a", "../path", "a/b", "a b", "a\n", "é"):
                self.assertFalse(valid_link_id(kind, value))
        self.assertFalse(valid_link_id("binding_id", "key.1"))
        for kind in ("object_id", "card_id"):
            self.assertTrue(valid_link_id(kind, "a." + "b" * 62))
            self.assertFalse(valid_link_id(kind, "a." + "b" * 63))
        for kind in ("other", None, []):
            self.assertFalse(valid_link_id(kind, "a"))
        with self.assertRaises(ValueError):
            InputLink("binding.1", None, 0)
        with self.assertRaises(ValueError):
            AuthorizedScope("scope.1", "clip", "consent", 0, 1, (0, 0, 1, 1))

    def test_pending_observations_and_proposals_are_not_truth(self):
        book = make_book()
        self.assertEqual(book.get_scope("scope1").clip_id, "clip1")
        self.assertEqual(book.get_evidence("e1").observations[0].card_id, "card1")
        self.assertEqual(book.get_proposal("p1").model_id, "model1")
        self.assertEqual(book.review_status("p1"), "pending")
        self.assertEqual(book.confirmed_truths(), ())
        with self.assertRaises(FrozenInstanceError):
            book.get_scope("scope1").clip_id = "other"

    def test_review_history_correction_rejection_and_cancel(self):
        book = make_book()
        before = book.to_json()
        self.assertIsNone(book.review("p1", "reviewer1", "cancel", 100))
        self.assertEqual(book.to_json(), before)
        book.review("p1", "reviewer1", "confirm", 101)
        self.assertEqual(book.confirmed_truths()[0].link.binding_id, "binding2")
        corrected = InputLink("binding1", None, 499, "card2")
        book.review("p1", "reviewer2", "correct", 102, corrected)
        self.assertEqual(book.confirmed_truths()[0].link, corrected)
        self.assertEqual(book.confirmed_truths()[0].review_sequence, 2)
        before = book.to_json()
        book.review("p1", "reviewer1", "cancel", 103)
        self.assertEqual(book.to_json(), before)
        book.review("p1", "reviewer1", "reject", 104)
        self.assertEqual(book.review_status("p1"), "reject")
        self.assertEqual(book.confirmed_truths(), ())
        self.assertEqual([r.decision for r in book.review_history("p1")],
                         ["confirm", "correct", "reject"])

    def test_round_trip_preserves_provenance_and_latest_truth(self):
        book = make_book()
        book.review("p1", "reviewer1", "correct", 1234, InputLink(None, "object2", 300))
        encoded = book.to_json()
        restored = EvidenceBook.from_json(encoded)
        self.assertEqual(restored.to_json(), encoded)
        self.assertEqual(restored.confirmed_truths(), book.confirmed_truths())
        self.assertEqual(restored.review_history("p1"), book.review_history("p1"))
        self.assertEqual(restored.get_scope("scope1"), book.get_scope("scope1"))
        self.assertEqual(restored.get_evidence("e1"), book.get_evidence("e1"))

    def test_invalid_changes_are_atomic(self):
        book = make_book()
        before = book.to_json()
        operations = (
            lambda: book.add_scope(AuthorizedScope("scope1", "clip2", "consent2", 0, 1, (0, 0, 1, 1))),
            lambda: book.add_evidence(Evidence("e2", "scope1", 99, 300)),
            lambda: book.add_evidence(Evidence("e2", "missing", 200, 300)),
            lambda: book.add_proposal(Proposal("p2", "missing", "model1", InputLink("b", None, 200))),
            lambda: book.add_proposal(Proposal("p2", "e1", "model1", InputLink("b", None, 500))),
            lambda: book.review("p1", "r", "correct", 1, InputLink("b", None, 500)),
            lambda: book.review("p1", "r", "confirm", 1, InputLink("b", None, 250)),
            lambda: book.review("p1", "r", "unknown", 1),
            lambda: book.review("missing", "r", "reject", 1),
        )
        for operation in operations:
            with self.assertRaises(ValueError):
                operation()
            self.assertEqual(book.to_json(), before)

    def test_boundaries_and_types(self):
        for rect in ((0, 0, 0, 1), (65535, 0, 1, 1), (0, 0, True, 1)):
            with self.assertRaises(ValueError):
                AuthorizedScope("s", "c", "a", 0, 10, rect)
        for link in (lambda: InputLink(None, None, 0),
                     lambda: InputLink("../path", None, 0),
                     lambda: InputLink("b", None, True),
                     lambda: InputLink("b", None, float("nan"))):
            with self.assertRaises(ValueError):
                link()
        with self.assertRaises(ValueError):
            Evidence("e", "s", 0, 10, (InputLink("b", None, 10),))
        self.assertEqual(Evidence("e", "s", 0, 10, (InputLink("b", None, 0),)).start_ms, 0)

    def test_untrusted_json_cannot_create_unreviewed_truth(self):
        book = make_book()
        doc = json.loads(book.to_json())
        self.assertEqual(EvidenceBook.from_json(json.dumps(doc)).confirmed_truths(), ())
        for change in (
            lambda d: d.update(version=True),
            lambda d: d.update(raw_video="not accepted"),
            lambda d: d["evidence"][0].update(scope_id="missing"),
            lambda d: d["proposals"][0]["link"].update(input_ms=500),
            lambda d: d["proposals"][0]["link"].update(input_ms=True),
            lambda d: d["reviews"].append({"sequence": 2, "proposal_id": "p1",
                "reviewer_id": "r", "reviewed_at_ms": 1, "decision": "confirm", "replacement": None}),
            lambda d: d["reviews"].append({"sequence": 1, "proposal_id": "p1",
                "reviewer_id": "r", "reviewed_at_ms": 1, "decision": "cancel", "replacement": None}),
        ):
            candidate = json.loads(book.to_json())
            change(candidate)
            with self.assertRaises(ValueError):
                EvidenceBook.from_json(json.dumps(candidate))
        for text in ('{"version":1,"version":1}', '{"version":NaN}', "[", "null"):
            with self.assertRaises(ValueError):
                EvidenceBook.from_json(text)


if __name__ == "__main__":
    unittest.main()
