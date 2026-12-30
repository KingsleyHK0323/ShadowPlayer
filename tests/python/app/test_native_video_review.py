"""Synthetic checks for local video evidence projections.

OpenAI-Codex_SourceCode03
OpenAI-Codex_MomentServiceX
OpenAI-Codex_TimingInsightZ
OpenAI-Codex_SavedPredictionAB
OpenAI-Codex_PredictionReview
OpenAI-Codex_PredictionBudget
OpenAI-Codex_ArchiveEvidenceAC
OpenAI-Codex_ReviewNamesAE
OpenAI-Codex_EvidenceTimingAZ
"""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.native_video_review import (
    _prediction_line, effective_link, review_projection, selected_evidence, visible_proposals,
)
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
)


def fixture():
    book = EvidenceBook()
    scopes = (
        AuthorizedScope("scopeA", "clipA", "authA", 100, 1000, (0, 0, 64, 48)),
        AuthorizedScope("scopeB", "clipB", "authB", 200, 1100, (0, 0, 64, 48)),
    )
    for scope in scopes:
        book.add_scope(scope)
    original = InputLink("bind1", "obj1", 500, "card1")
    observed = InputLink(None, "obj1", 500, None)
    other = InputLink("bind2", "obj2", 700, "card2")
    book.add_evidence(Evidence("evA", "scopeA", 500, 501, (observed,)))
    book.add_evidence(Evidence("evB", "scopeB", 700, 701))
    a = Proposal("propA", "evA", "local_model", original)
    b = Proposal("propB", "evB", "local_model", other)
    book.add_proposal(b)
    book.add_proposal(a)
    masks = ((0, 0, 8, 8),)
    features = (
        FeatureEvidence("evA", "clipA", "a" * 64, "scopeA", masks,
                        Frame(500, (1,) * 64, 0, None, None)),
        FeatureEvidence("evB", "clipB", "b" * 64, "scopeB", (),
                        Frame(700, (2,) * 64, 0, None, None)),
    )
    clips = [
        {"id": s.clip_id, "sha256": sha * 64, "path": "private-source-path",
         "start": s.start_ms, "end": s.end_ms, "masks": [list(r) for r in m],
         "area": {"scope_id": s.id, "authorization_id": s.authorization_id, "rect": list(s.rect)}}
        for s, sha, m in ((scopes[0], "a", masks), (scopes[1], "b", ()))
    ]
    state = {"version": 1, "clips": clips, "book": json.loads(book.to_json()),
             "features": [{"evidence_id": f.evidence_id, "clip_id": f.clip_id,
                           "clip_sha256": f.clip_sha256, "scope_id": f.scope_id,
                           "masks": [list(r) for r in f.masks], "frame": f.frame.to_dict()}
                          for f in features],
             "configurations": [], "sync": []}
    knowledge = {"binding_id": {"bind1": "Same", "bind2": "Same"},
                 "object_id": {"obj1": "Object", "obj2": "Object"},
                 "card_id": {"card1": "Card", "card2": "Card"}}
    return book, state, features, a, b, knowledge


def timing_fixture(rows):
    from shadowplayer_worker.app.native_video_moments import annotation_window

    book = EvidenceBook()
    scopes = {
        "A": AuthorizedScope("scopeA", "clipA", "authA", 0, 5000, (0, 0, 64, 48)),
        "B": AuthorizedScope("scopeB", "clipB", "authB", 0, 5000, (0, 0, 64, 48)),
        "old": AuthorizedScope("scopeOld", "clipA", "authOld", 0, 5000, (0, 0, 80, 60)),
    }
    for scope in scopes.values():
        book.add_scope(scope)
    features = []
    masks = ((0, 0, 8, 8),)
    for index, (which, at, input_ms, binding, decision, reviewer) in enumerate(rows):
        scope = scopes[which]
        eid, pid = "e" + str(index), "p" + str(index)
        book.add_evidence(Evidence(eid, scope.id, *annotation_window(at, 0, 5000)))
        link = InputLink(binding, "obj1", input_ms, "card1")
        book.add_proposal(Proposal(pid, eid, "local_model", link))
        if decision is not None:
            book.review(pid, reviewer, decision, at)
        digest = ("b" if which == "B" else "a") * 64
        features.append(FeatureEvidence(eid, scope.clip_id, digest, scope.id, masks,
                                        Frame(at, (at % 256,) * 64, 0, None, None)))
    clips = []
    for key, digest in (("A", "a"), ("B", "b")):
        scope = scopes[key]
        clips.append({"id": scope.clip_id, "sha256": digest * 64, "path": "private-source-path",
                      "start": 0, "end": 5000, "masks": [list(r) for r in masks],
                      "area": {"scope_id": scope.id, "authorization_id": scope.authorization_id,
                               "rect": list(scope.rect)}})
    features = tuple(features)
    state = {"version": 1, "clips": clips, "book": json.loads(book.to_json()),
             "features": [f._data() for f in features], "configurations": [], "sync": []}
    knowledge = {"binding_id": {"bind1": "First", "bind2": "Second"},
                 "object_id": {"obj1": "Object"}, "card_id": {"card1": "Card"}}
    return book, state, features, book.get_proposal("p0"), book.get_proposal("p1"), knowledge


def select(data, **overrides):
    book, state, features, a, _b, knowledge = data
    args = dict(book=book, state=state, features=features, clip=state["clips"][0],
                proposal=a, knowledge=knowledge, language="en-US", game_id="1" * 32, revision=1)
    args.update(overrides)
    return selected_evidence(**args)


class VideoReviewProjectionTests(unittest.TestCase):
    def test_current_timing_requires_live_verification_and_latest_review(self):
        data = timing_fixture([("A", 1000, 900, "bind1", "confirm", "local_user")])
        book, state = data[:2]
        languages = (
            ("en-US", "100 ms earlier", "100 ms later", "simultaneous", "Saved review only"),
            ("en-GB", "100 ms earlier", "100 ms later", "simultaneous", "Saved review only"),
            ("zh-HK", "早 100 毫秒", "晚 100 毫秒", "同時", "僅為已儲存覆核"),
            ("zh-TW", "早 100 毫秒", "晚 100 毫秒", "同時", "僅為已儲存檢視"),
            ("zh-CN", "早 100 毫秒", "晚 100 毫秒", "同时", "仅为已保存审核"),
        )
        for language, earlier, later, same, saved in languages:
            with self.subTest(language=language):
                self.assertIn(saved, select(data, language=language)["description"])
                self.assertIn(saved, select(data, language=language, locally_verified=1)["description"])
                self.assertIn(earlier, select(data, language=language, locally_verified=True)["description"])
        for input_ms, wording in ((1000, "simultaneous"), (1100, "100 ms later")):
            book.review("p0", "local_user", "correct", 1000, InputLink("bind2", "obj1", input_ms, "card1"))
            state["book"] = json.loads(book.to_json())
            self.assertIn(wording, select(data, locally_verified=True)["description"])
        book.review("p0", "local_user", "reject", 1000)
        state["book"] = json.loads(book.to_json())
        self.assertNotIn("This session's verified", select(data, locally_verified=True)["description"])
        book.review("p0", "imported", "confirm", 1000)
        state["book"] = json.loads(book.to_json())
        self.assertIn("Saved review only", select(data, locally_verified=True)["description"])

    def test_current_timing_does_not_use_pending_or_inactive_scope(self):
        pending = timing_fixture([("A", 1000, 1000, "bind1", None, "local_user")])
        self.assertNotIn("This session's verified", select(pending, locally_verified=True)["description"])
        data = timing_fixture([("old", 1000, 1000, "bind1", "confirm", "local_user")])
        text = select(data, locally_verified=True)["description"]
        self.assertNotIn("This session's verified", text)
        self.assertIn("Saved review only", text)



    def test_wide_window_is_exact_and_reports_frame_input_and_signed_offset(self):
        data = fixture()
        _book, state, features, _a, _b, knowledge = data
        raw = deepcopy(state["book"])
        raw["evidence"][0]["start_ms"] = 100
        raw["evidence"][0]["end_ms"] = 1000
        book = EvidenceBook.from_json(json.dumps(raw))
        state["book"] = json.loads(book.to_json())
        a, b = book.get_proposal("propA"), book.get_proposal("propB")
        corrected = InputLink("bind2", "obj2", 100, "card2")
        book.review(a.id, "local_user", "correct", 100, corrected)
        state["book"] = json.loads(book.to_json())
        data = (book, state, features, a, b, knowledge)
        view = select(data)
        self.assertTrue(view["can_correct"])
        self.assertIn("Frame PTS (ms): 500", view["description"])
        self.assertIn("earlier negative, later positive): -400", view["description"])
        self.assertIn("100..999", view["description"])
        raw = deepcopy(state["book"])
        raw["evidence"][0]["end_ms"] = 999
        bad = EvidenceBook.from_json(json.dumps(raw))
        state["book"] = json.loads(bad.to_json())
        with self.assertRaises(ValueError):
            select((bad, state, features, bad.get_proposal("propA"), bad.get_proposal("propB"), knowledge))

    def test_timing_uses_only_distinct_confirmed_matching_frames(self):
        data = timing_fixture([
            ("A", 1000, 1000, "bind1", "confirm", "local_user"),
            ("A", 0, 0, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind1", "confirm", "local_user"),
            ("A", 3000, 3100, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind1", "confirm", "local_user"),
        ])
        for lang in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(lang=lang):
                text = select(data, language=lang)["description"]
                self.assertIn("-100", text)
                self.assertIn("+100", text)
                self.assertIn("earlier=1, same=2, later=1" if lang.startswith("en-")
                              else "同刻=2", text)
                self.assertIn("not measured key presses" if lang.startswith("en-")
                              else ("非实际按键测量" if lang == "zh-CN" else "非實際按鍵量測"), text)
                self.assertNotIn("private-source-path", text)

    def test_timing_conflicts_cross_scope_and_untrusted_reviews_do_not_vote(self):
        base = [
            ("A", 1000, 1000, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind1", "confirm", "local_user"),
        ]
        extras = [
            ("A", 2000, 2000, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind2", "confirm", "local_user"),
        ]
        for conflict in extras:
            with self.subTest(conflict=conflict):
                text = select(timing_fixture(base + [conflict]))["description"]
                self.assertNotIn("Human annotation timing", text)
        for extra in [
            ("B", 2000, 1900, "bind1", "confirm", "local_user"),
            ("old", 2000, 1900, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind1", "reject", "local_user"),
            ("A", 2000, 1900, "bind1", None, "local_user"),
            ("A", 2000, 1900, "bind1", "confirm", "imported"),
            ("A", 2000, 1900, "unknown", "confirm", "local_user"),
            ("A", 2000, 1900, None, "confirm", "local_user"),
        ]:
            with self.subTest(extra=extra):
                text = select(timing_fixture([base[0], extra]))["description"]
                self.assertNotIn("Human annotation timing", text)

    def test_timing_uses_latest_correction_and_rejection(self):
        data = timing_fixture([
            ("A", 1000, 1000, "bind1", "confirm", "local_user"),
            ("A", 2000, 1900, "bind2", "confirm", "local_user"),
        ])
        book, state = data[:2]
        book.review("p1", "local_user", "correct", 2000, InputLink("bind1", "obj1", 2100, "card1"))
        state["book"] = json.loads(book.to_json())
        self.assertIn("earlier=0, same=1, later=1", select(data)["description"])
        book.review("p1", "local_user", "reject", 2000)
        state["book"] = json.loads(book.to_json())
        self.assertNotIn("Human annotation timing", select(data)["description"])

    def test_optional_timing_does_not_displace_a_full_description(self):
        from shadowplayer_worker.app.native_video_review import _append_timing

        full = "x" * 4096
        self.assertEqual(_append_timing(full, "summary"), full)
        self.assertEqual(_append_timing("x" * 4088, "summary"), "x" * 4088 + "\nsummary")
        self.assertEqual(_append_timing(full, None), full)

    def test_only_selected_clip_in_persisted_order(self):
        book, state, _features, a, b, _knowledge = fixture()
        self.assertEqual(visible_proposals(book, state, None), ())
        self.assertEqual(visible_proposals(book, state, state["clips"][0]), (a,))
        self.assertEqual(visible_proposals(book, state, state["clips"][1]), (b,))
        extra = Proposal("propA2", "evA", "local_model", a.link)
        book.add_proposal(extra)
        state["book"] = json.loads(book.to_json())
        self.assertEqual(visible_proposals(book, state, state["clips"][0]), (a, extra))
        with self.assertRaises(ValueError):
            visible_proposals(book, state, {**state["clips"][0], "sha256": "c" * 64})

    def test_correction_then_rejection_keeps_link_but_not_truth(self):
        data = fixture()
        book, state, _features, a, b, _knowledge = data
        corrected = InputLink("bind2", "obj2", 500, "card2")
        book.review(a.id, "user", "correct", 500, corrected)
        book.review(a.id, "user", "reject", 500)
        state["book"] = json.loads(book.to_json())
        self.assertEqual(effective_link(book, a), corrected)
        links, statuses = review_projection(book, (a, b))
        self.assertEqual(links[a.id], corrected)
        self.assertEqual(statuses[a.id], "reject")
        self.assertEqual(statuses[b.id], "pending")
        self.assertEqual(book.confirmed_truths(), ())
        view = select(data)
        self.assertIn("Same [bind1]", view["description"])
        self.assertIn("Same [bind2]", view["description"])
        self.assertIn("Rejected, not training truth", view["description"])
        self.assertTrue(view["can_confirm"])

    def test_names_are_not_ids_and_missing_names_disable_confirmation(self):
        data = fixture()
        view = select(data)
        self.assertEqual(set(view), {"proposal_id", "clip_id", "receipt", "description",
                                     "can_confirm", "can_correct"})
        self.assertRegex(view["receipt"], r"^[0-9a-f]{64}$")
        self.assertTrue(view["can_confirm"])
        self.assertTrue(view["can_correct"])
        self.assertIn("Same [bind1]", view["description"])
        self.assertIn("Object [obj1]", view["description"])
        self.assertIn("Card [card1]", view["description"])
        self.assertNotIn("private-source-path", view["description"])
        knowledge = deepcopy(data[-1])
        del knowledge["card_id"]["card1"]
        missing = select(data, knowledge=knowledge)
        self.assertFalse(missing["can_confirm"])
        self.assertFalse(missing["can_correct"])
        self.assertIn("Name unavailable [card1]", missing["description"])
        self.assertNotEqual(view["receipt"], missing["receipt"])
        knowledge["binding_id"]["bind1"] = "C:\\private\\file"
        self.assertNotIn("C:\\private", select(data, knowledge=knowledge)["description"])

    def test_manual_name_limits_and_unsafe_names(self):
        data = fixture()
        for kind, key, limit in (("binding_id", "bind1", 128),
                                 ("object_id", "obj1", 200), ("card_id", "card1", 200)):
            knowledge = deepcopy(data[-1])
            knowledge[kind][key] = "名" * limit
            view = select(data, knowledge=knowledge)
            self.assertTrue(view["can_confirm"])
            self.assertIn(knowledge[kind][key], view["description"])
            for invalid in ("x" * (limit + 1), " leading", "trailing ", "a/b",
                            "a\\b", "a:b", "a\nb", "a\u200bb", True):
                with self.subTest(kind=kind, invalid=repr(invalid)):
                    knowledge[kind][key] = invalid
                    view = select(data, knowledge=knowledge)
                    self.assertFalse(view["can_confirm"])
                    self.assertFalse(view["can_correct"])
                    self.assertIn("Name unavailable", view["description"])

    def test_dotted_manual_ids_remain_bound_to_known_names(self):
        data = fixture()
        book, state, features, a, b, knowledge = data
        raw = json.dumps(state["book"]).replace('"obj1"', '"obj.part"').replace('"card1"', '"card.part"')
        book = EvidenceBook.from_json(raw)
        state = deepcopy(state)
        state["book"] = json.loads(book.to_json())
        knowledge = deepcopy(knowledge)
        knowledge["object_id"]["obj.part"] = knowledge["object_id"].pop("obj1")
        knowledge["card_id"]["card.part"] = knowledge["card_id"].pop("card1")
        data = (book, state, features, book.get_proposal(a.id), book.get_proposal(b.id), knowledge)
        view = select(data)
        self.assertTrue(view["can_confirm"] and view["can_correct"])
        self.assertIn("Object [obj.part]", view["description"])
        self.assertIn("Card [card.part]", view["description"])
        del knowledge["object_id"]["obj.part"]
        view = select(data)
        self.assertFalse(view["can_confirm"] or view["can_correct"])
        self.assertIn("Name unavailable [obj.part]", view["description"])

    def test_old_scope_is_displayed_but_cannot_correct_current_scope(self):
        data = fixture()
        book, state, _features, _a, _b, _knowledge = data
        before = select(data)
        book.add_scope(AuthorizedScope("scopeNew", "clipA", "authNew", 100, 1000, (0, 0, 80, 60)))
        state["book"] = json.loads(book.to_json())
        state["clips"][0]["area"] = {"scope_id": "scopeNew", "authorization_id": "authNew",
                                      "rect": [0, 0, 80, 60]}
        after = select(data, revision=2)
        self.assertIn("scopeA", after["description"])
        self.assertIn("0, 0, 8, 8", after["description"])
        self.assertTrue(after["can_confirm"])
        self.assertFalse(after["can_correct"])
        self.assertNotEqual(before["receipt"], after["receipt"])

    def test_changed_masks_and_absent_area_do_not_allow_correction(self):
        data = fixture()
        state = data[1]
        state["clips"][0]["masks"] = []
        self.assertFalse(select(data)["can_correct"])
        state["clips"][0]["area"] = None
        self.assertFalse(select(data)["can_correct"])

    def test_wrong_clip_revision_state_and_features_are_rejected(self):
        data = fixture()
        book, state, features, a, b, _knowledge = data
        for kwargs in ({"clip": state["clips"][1]}, {"proposal": b}, {"revision": True},
                       {"game_id": "not-a-game"}, {"features": (features[1],)},
                       {"language": "unknown"}):
            with self.subTest(kwargs=tuple(kwargs)), self.assertRaises(ValueError):
                select(data, **kwargs)
        altered = deepcopy(state)
        altered["features"][0]["frame"]["at_ms"] = 501
        with self.assertRaises(ValueError):
            select(data, state=altered)
        book.review(a.id, "user", "confirm", 500)
        with self.assertRaises(ValueError):
            select(data)
        state["book"] = json.loads(book.to_json())
        self.assertNotEqual(select(data)["receipt"], select(data, revision=2)["receipt"])

    def test_saved_anchors_are_not_authenticated_conversions(self):
        data = fixture()
        state = data[1]
        state["sync"] = [
            {"id": f"sync{i}", "source": "clipA", "target": "clipB",
             "source_ms": 500 + i, "target_ms": 600 + i} for i in range(3)
        ]
        description = select(data)["description"]
        self.assertIn("Saved sync anchors (unverified, none selected): 3", description)
        self.assertNotIn("clipB", description)
        self.assertIn("No verified time conversion", description)
        state["sync"][0]["target_ms"] = 1100
        with self.assertRaises(ValueError):
            select(data)

    def test_all_languages_are_bounded_and_bind_display(self):
        data = fixture()
        languages = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        views = [select(data, language=lang) for lang in languages]
        self.assertEqual(len({v["receipt"] for v in views}), 5)
        for v in views:
            self.assertLessEqual(len(v["description"]), 4096)
            self.assertIn("scopeA", v["description"])
            self.assertIn("bind1", v["description"])
            self.assertIs(type(v["can_confirm"]), bool)
            self.assertIs(type(v["can_correct"]), bool)

    def test_oversized_description_is_rejected_without_truncation(self):
        data = fixture()
        book, state, features, a, b, knowledge = data
        raw = deepcopy(state["book"])
        observation = {"binding_id": "bind1", "object_id": "obj1",
                       "card_id": "card1", "input_ms": 500}
        raw["evidence"][0]["observations"] = [observation.copy() for _ in range(16)]
        book = EvidenceBook.from_json(json.dumps(raw))
        state["book"] = json.loads(book.to_json())
        for table in knowledge.values():
            for key in table:
                table[key] = "x" * 128
        with self.assertRaises(ValueError):
            select((book, state, features, a, b, knowledge))
        knowledge["binding_id"]["bind1"] = "x" * 129
        self.assertFalse(select(fixture(), knowledge=knowledge)["can_confirm"])


class SavedPredictionTests(unittest.TestCase):
    @staticmethod
    def data():
        from shadowplayer_worker.app.native_video_moments import annotation_window

        book = EvidenceBook()
        features, clips = [], []
        for i, digest in enumerate(("a", "b", "c")):
            scope = AuthorizedScope(f"scope{i}", f"clip{i}", f"auth{i}", 0, 2000, (0, 0, 64, 48))
            book.add_scope(scope)
            eid, pid = f"ev{i}", f"prop{i}"
            book.add_evidence(Evidence(eid, scope.id, *annotation_window(500, 0, 2000)))
            link = InputLink("target" if i == 0 else "bind1", "obj1", 500 if i == 0 else 490, "card1")
            book.add_proposal(Proposal(pid, eid, "local_model", link))
            if i:
                book.review(pid, "local_user", "confirm", 500)
            features.append(FeatureEvidence(eid, scope.clip_id, digest * 64, scope.id, (),
                                            Frame(500, (10,) * 64, 0, None, None)))
            clips.append({"id": scope.clip_id, "sha256": digest * 64, "path": "private-source-path",
                          "start": 0, "end": 2000, "masks": [],
                          "area": {"scope_id": scope.id, "authorization_id": scope.authorization_id,
                                   "rect": list(scope.rect)}})
        state = {"version": 1, "clips": clips, "book": json.loads(book.to_json()),
                 "features": [f._data() for f in features], "configurations": [], "sync": []}
        knowledge = {"binding_id": {"target": "Target", "bind1": "Jump"},
                     "object_id": {"obj1": "Object"}, "card_id": {"card1": "Card"}}
        return book, state, tuple(features), book.get_proposal("prop0"), book.get_proposal("prop1"), knowledge

    def test_prediction_manual_ids_are_validated_by_kind(self):
        from types import SimpleNamespace

        knowledge = {"binding_id": {"bind1": "Binding"},
                     "object_id": {"obj.part": "Object"}, "card_id": {"card.part": "Card"}}

        def line(label):
            result = SimpleNamespace(status="predicted", label=label, support=2)
            return _prediction_line(result, other=False, knowledge=knowledge, language="en-US")

        valid = line(("bind1", "obj.part", "card.part"))
        self.assertIn("Binding", valid)
        self.assertIn("Object", valid)
        self.assertIn("Card", valid)
        self.assertIn("support: 2", valid)
        for label in (("bind.part", "obj.part", "card.part"),
                      ("bind1", "obj/part", "card.part"),
                      ("bind1", "obj.part", "a." + "x" * 63),
                      ("bind1", True, "card.part")):
            with self.subTest(label=label):
                self.assertNotIn("support:", line(label))
        unknown = line(("bind1", "unknown.part", "card.part"))
        self.assertIn("Name unavailable", unknown)
        self.assertNotIn("unknown.part", unknown)

    def test_replay_and_independent_are_separate_and_receipts_stable(self):
        data = self.data()
        first = select(data)
        self.assertEqual(first, select(data))
        lines = first["description"].splitlines()
        replay = next(line for line in lines if line.startswith("Saved replay"))
        other = next(line for line in lines if line.startswith("Other sources"))
        self.assertIn("Jump", replay)
        self.assertIn("support: 2", replay)
        self.assertIn("may include original samples", replay)
        self.assertIn("Jump", other)
        self.assertIn("sources: 2", other)
        self.assertIn("estimated human annotation offset (ms; not measured): -10", other)
        self.assertNotIn("Target", replay + other)
        self.assertNotIn("private-source-path", first["description"])
        self.assertTrue(first["can_confirm"] and first["can_correct"])

    def test_locales_missing_names_and_unavailable_api_do_not_change_gates(self):
        data = self.data()
        for language, replay, other in (
            ("en-US", "Saved replay", "Other sources"), ("en-GB", "Saved replay", "Other sources"),
            ("zh-HK", "已儲存重播", "其他來源"), ("zh-TW", "已儲存重播", "其他來源"),
            ("zh-CN", "已保存重放", "其他来源"),
        ):
            view = select(data, language=language)
            self.assertTrue(any(line.startswith(replay) for line in view["description"].splitlines()))
            self.assertTrue(any(line.startswith(other) for line in view["description"].splitlines()))
            self.assertLessEqual(len(view["description"]), 4096)
        knowledge = deepcopy(data[-1])
        del knowledge["binding_id"]["bind1"]
        view = select(data, knowledge=knowledge)
        lines = "\n".join(line for line in view["description"].splitlines()
                          if line.startswith(("Saved replay", "Other sources")))
        self.assertIn("Name unavailable", lines)
        self.assertNotIn("bind1", lines)
        self.assertTrue(view["can_confirm"] and view["can_correct"])
        without_area = deepcopy(data[1])
        without_area["clips"][0]["area"] = None
        no_grant = select(data, state=without_area, clip=without_area["clips"][0])
        self.assertFalse(no_grant["can_correct"])
        self.assertNotEqual(view["receipt"], no_grant["receipt"])

    def test_missing_model_api_preserves_review_and_marks_unavailable(self):
        from unittest.mock import patch
        from shadowplayer_worker.learning.video_learning import VideoModel

        data = self.data()
        with patch.object(VideoModel, "predict_other_sources", None, create=True):
            view = select(data)
        self.assertIn("Other sources · unavailable", view["description"])
        self.assertTrue(view["can_confirm"] and view["can_correct"])

    def test_prediction_budget_keeps_full_review_and_uses_compact_pair(self):
        from shadowplayer_worker.app.native_video_review import _append_predictions

        full = ("Saved replay · suggestion · " + "x" * 40, "Other sources · suggestion")
        compact = ("Saved replay · suggestion", "Other sources · insufficient · details shortened")
        full_size = len("\n".join(full)) + 1
        compact_size = len("\n".join(compact)) + 1
        original = "界" * (4096 - full_size)
        self.assertEqual(_append_predictions(original, full, compact), original + "\n" + "\n".join(full))
        original += "界"
        self.assertEqual(_append_predictions(original, full, compact), original + "\n" + "\n".join(compact))
        original = "界" * (4096 - compact_size)
        self.assertEqual(len(_append_predictions(original, full, compact)), 4096)
        self.assertEqual(_append_predictions(original + "界", full, compact), original + "界")
        self.assertEqual(_append_predictions("x" * 4096, full, compact), "x" * 4096)

    def test_compact_prediction_labels_and_receipt_remain_local(self):
        from unittest.mock import patch
        from shadowplayer_worker.app import native_video_review as review

        data = self.data()
        # All five languages retain the file identity caveat.
        for language in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            full, compact = review._saved_prediction_lines(
                review.VideoModel(data[0], data[2]), data[2][0],
                data[0].get_scope("scope0"), data[-1], language)
            self.assertNotEqual(full, compact)
            self.assertIn("SHA-256", full[1])
            self.assertIn("SHA-256", compact[1])
            self.assertIn(review._PREDICTION_WORDS["shortened"][review._LANGUAGES.index(language)], compact[1])
        compact = ("Saved replay · suggestion", "Other sources · suggestion · details shortened")
        with patch.object(review, "_saved_prediction_lines", return_value=(("x" * 4096, "y"), compact)):
            first, second = select(data), select(data)
        self.assertEqual(first, second)
        self.assertIn("\n".join(compact), first["description"].split("Saved image change")[0])
        self.assertTrue(first["can_confirm"] and first["can_correct"])
        self.assertIn("scope0", first["description"])
        self.assertNotIn("private-source-path", first["description"])
        with patch.object(review, "_saved_prediction_lines",
                          return_value=(("Saved replay · suggestion", "Other sources · suggestion"), compact)):
            changed = select(data)
        self.assertNotEqual(first["receipt"], changed["receipt"])
        self.assertEqual((first["can_confirm"], first["can_correct"]),
                         (changed["can_confirm"], changed["can_correct"]))

    def test_no_other_sources_is_explicit(self):
        data = fixture()
        view = select(data)
        self.assertIn("Other sources · insufficient", view["description"])
        self.assertNotIn("private-source-path", view["description"])


class SavedFrameSummaryTests(unittest.TestCase):
    def test_saved_frame_locales_and_zero_are_distinct_from_missing(self):
        from shadowplayer_worker.app.native_video_review import _saved_frame_line

        missing = Frame(500, (17,) * 64, 0, None, None)
        zero = Frame(500, (17,) * 64, 0, 0, 0)
        shifted = Frame(500, (17,) * 64, 375, -4, 2)
        for language, absent in zip(("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"),
                                    ("no displacement estimate", "no displacement estimate",
                                     "無位移估算", "無位移估算", "无位移估算")):
            with self.subTest(language=language):
                self.assertIn(absent, _saved_frame_line(missing, language))
                self.assertIn("0.000", _saved_frame_line(zero, language))
                self.assertIn("+0, +0 px", _saved_frame_line(zero, language))
                line = _saved_frame_line(shifted, language)
                self.assertIn("0.375", line)
                self.assertIn("-4, +2 px", line)
                self.assertNotIn("\n", line)

    def test_saved_summary_needs_no_media_and_is_bound_to_receipt(self):
        from dataclasses import replace
        from unittest.mock import patch

        book, state, features, a, b, knowledge = fixture()
        state["clips"][0]["area"] = None
        data = (book, state, features, a, b, knowledge)
        with patch("builtins.open", side_effect=AssertionError("unexpected media access")):
            first = select(data)
            self.assertEqual(first, select(data))
        self.assertFalse(first["can_correct"])
        self.assertIn("Saved image change 0.000", first["description"])
        self.assertIn("no displacement estimate", first["description"])
        self.assertNotIn("private-source-path", first["description"])
        updated = replace(features[0], frame=replace(features[0].frame, change_milli=375, dx=-4, dy=2))
        changed_features = (updated,) + features[1:]
        state["features"] = [f._data() for f in changed_features]
        second = select((book, state, changed_features, a, b, knowledge))
        self.assertIn("0.375", second["description"])
        self.assertIn("-4, +2 px", second["description"])
        self.assertNotEqual(first["receipt"], second["receipt"])
        self.assertFalse(second["can_correct"])

    def test_optional_frame_line_never_displaces_prior_review(self):
        from shadowplayer_worker.app.native_video_review import _append_timing, _saved_frame_line

        line = _saved_frame_line(Frame(0, (0,) * 64, 1000, 0, -1), "en-US")
        original = "界" * (4095 - len(line))
        self.assertEqual(len(_append_timing(original, line)), 4096)
        self.assertEqual(_append_timing(original + "界", line), original + "界")
        self.assertEqual(_append_timing("x" * 4096, line), "x" * 4096)



if __name__ == "__main__":
    unittest.main()
