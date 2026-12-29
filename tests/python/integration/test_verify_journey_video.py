"""Synthetic checks for the hosted journey video evidence verifier.

OpenAI-Codex_journey_fixture_u
OpenAI-Codex_EvidenceJourneyW
OpenAI-Codex_MomentJourneyX
OpenAI-Codex_JourneyVideoAG
"""

import copy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from . import verify_journey_video as media

ALT_ID = "e" * 32


class Failure(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def require(condition, code):
    if not condition:
        raise Failure(code)


def decode(data):
    import json
    return json.loads(data)


def same(left, right):
    import json
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


JOURNEY = SimpleNamespace(qa=SimpleNamespace(require=require, Failure=Failure, decode=decode),
                          studio_same_json=same)


def evidence():
    return media.MediaEvidence(Path("/synthetic/home"), Path("/synthetic/bundle"),
                               Path("/synthetic/app/ShadowPlayer"), "linux", "a" * 32,
                               2, "b" * 64, ((), 12, "c" * 64), (), (), "d" * 32)


def state_for(ev):
    scope = {"id": "scope", "authorization_id": "auth", "clip_id": "clip",
             "start_ms": 0, "end_ms": 1000, "rect": [0, 0, 64, 48]}
    times = (0, 500)
    evidence_ids = [f"{i + 1:032x}" for i in range(2)]
    proposal_ids = [f"{i + 3:032x}" for i in range(2)]
    return {"version": 1,
            "clips": [{"id": "clip", "sha256": ev.source[2], "path": str(ev.home / "synthetic.mp4"),
                       "start": 0, "end": 1000, "masks": [[0, 0, 8, 8]],
                       "area": {"scope_id": "scope", "authorization_id": "auth",
                                "rect": [0, 0, 64, 48]}}],
            "book": {"version": 1, "scopes": [scope], "evidence": [
                {"id": evidence_ids[i], "scope_id": "scope", "start_ms": 0, "end_ms": 1000,
                 "observations": []} for i, t in enumerate(times)],
                "proposals": [
                    {"id": proposal_ids[i], "model_id": "manual", "evidence_id": evidence_ids[i],
                     "link": {"binding_id": None, "object_id": ev.object_id, "input_ms": t,
                              "card_id": None}} for i, t in enumerate(times)],
                "reviews": [
                    {"sequence": sequence, "proposal_id": proposal_ids[index], "reviewer_id": "local_user",
                     "reviewed_at_ms": 80 if sequence in (3, 4, 5) else times[index], "decision": decision,
                     "replacement": ({"binding_id": None, "object_id": ev.object_id if sequence == 7 else ALT_ID,
                                      "input_ms": 0 if sequence == 7 else 80, "card_id": None}
                                     if decision == "correct" else None)}
                    for sequence, (index, decision) in enumerate((
                        (0, "confirm"), (1, "confirm"), (0, "correct"), (0, "correct"),
                        (0, "reject"), (1, "confirm"), (0, "correct"), (0, "confirm")), 1)]},
            "features": [{"evidence_id": evidence_ids[i], "clip_id": "clip", "clip_sha256": ev.source[2],
                          "scope_id": "scope", "masks": [[0, 0, 8, 8]], "frame": {"at_ms": t,
                                    "luma": [0] + [10 + 10 * i] * 63,
                                    "change_milli": 0 if i == 0 else 38, "dx": None, "dy": None}}
                         for i, t in enumerate(times)],
            "configurations": [], "sync": []}


def report():
    return {"streams": [{"codec_name": "mpeg4", "width": 64, "height": 48, "nb_read_frames": "2"}],
            "frames": [{"pts_time": "0.000000"}, {"pts_time": "0.500000"}]}


class JourneyVideoTests(unittest.TestCase):
    def test_exact_probe_and_reject_wrong_timing_dimensions_or_types(self):
        import json
        media._probe_report(json.dumps(report()).encode(), JOURNEY)
        for group, key, value in (("frames", "pts_time", "0.400000"),
                                  ("streams", "width", True), ("streams", "height", 49),
                                  ("streams", "codec_name", "h264"), ("streams", "nb_read_frames", "1")):
            altered = report()
            altered[group][0][key] = value
            with self.subTest(group=group, key=key), self.assertRaises(Failure):
                media._probe_report(json.dumps(altered).encode(), JOURNEY)
        with self.assertRaises(Failure):
            media._probe_report(b"x" * (media.PROBE_LIMIT + 1), JOURNEY)

    def test_exact_video_binding_and_reject_modified_evidence(self):
        ev = evidence()
        original = state_for(ev)
        media._check_video(original, ev, JOURNEY, ALT_ID)
        changes = (
            lambda s: s["clips"][0].update(sha256="d" * 64),
            lambda s: s["clips"][0].update(path="elsewhere.mp4"),
            lambda s: s["clips"][0].update(start=False),
            lambda s: s["clips"][0].update(masks=[]),
            lambda s: s["clips"][0]["area"].update(rect=[0, 0, 63, 48]),
            lambda s: s["book"]["scopes"][0].update(authorization_id="other"),
            lambda s: s["features"][1]["frame"].update(at_ms=499),
            lambda s: s["features"][1].update(evidence_id=s["features"][0]["evidence_id"]),
            lambda s: s["features"][1].update(masks=[]),
            lambda s: s["features"][0]["frame"]["luma"].__setitem__(0, 1),
            lambda s: s["features"][0]["frame"].update(change_milli=1),
            lambda s: s["features"][1]["frame"].update(change_milli=0),
            lambda s: s["features"][1]["frame"].update(dx=0, dy=0),
            lambda s: s["features"][1]["frame"].update(dx=1, dy=None),
            lambda s: s["book"]["evidence"][1].update(start_ms=0, end_ms=1),
            lambda s: s["book"]["evidence"][0].update(end_ms=999),
            lambda s: s["book"]["evidence"][1].update(start_ms=False),
            lambda s: s.update(configurations=[{}]),
        )
        for change in changes:
            altered = copy.deepcopy(original)
            change(altered)
            with self.subTest(change=change), self.assertRaises(Failure):
                media._check_video(altered, ev, JOURNEY, ALT_ID)

    def test_manual_reviews_match_both_frames_independent_of_order(self):
        ev = evidence()
        state = state_for(ev)
        media._check_video(state, ev, JOURNEY, ALT_ID)
        state["features"].reverse()
        for key in ("evidence", "proposals", "reviews"):
            state["book"][key].reverse()
        media._check_video(state, ev, JOURNEY, ALT_ID)

    def test_manual_reviews_reject_missing_duplicate_or_mismatched_records(self):
        ev = evidence()
        original = state_for(ev)
        changes = (
            lambda s: s["book"]["proposals"].clear(),
            lambda s: s["book"]["reviews"].clear(),
            lambda s: s["book"]["proposals"].pop(),
            lambda s: s["book"]["reviews"].pop(),
            lambda s: s["book"]["proposals"].append(copy.deepcopy(s["book"]["proposals"][0])),
            lambda s: s["book"]["reviews"].append(copy.deepcopy(s["book"]["reviews"][0])),
            lambda s: s["book"]["proposals"][1].update(id=s["book"]["proposals"][0]["id"]),
            lambda s: s["book"]["proposals"][0].update(id="not-a-generated-id"),
            lambda s: s["book"]["proposals"][1].update(evidence_id=s["book"]["proposals"][0]["evidence_id"]),
            lambda s: s["book"]["proposals"][0].update(evidence_id="f" * 32),
            lambda s: s["book"]["proposals"][0].update(model_id="local_model"),
            lambda s: s["book"]["proposals"][0]["link"].update(object_id="e" * 32),
            lambda s: s["book"]["proposals"][0]["link"].update(binding_id="binding"),
            lambda s: s["book"]["proposals"][0]["link"].update(card_id="card"),
            lambda s: s["book"]["proposals"][0]["link"].update(input_ms=500),
            lambda s: s["book"]["proposals"][0]["link"].update(input_ms=False),
            lambda s: s["book"]["reviews"][0].update(proposal_id=s["book"]["reviews"][1]["proposal_id"]),
            lambda s: s["book"]["reviews"][0].update(proposal_id="f" * 32),
            lambda s: s["book"]["reviews"][0].update(reviewer_id="remote"),
            lambda s: s["book"]["reviews"][0].update(decision="reject"),
            lambda s: s["book"]["reviews"][0].update(decision="correct"),
            lambda s: s["book"]["reviews"][0].update(replacement={}),
            lambda s: s["book"]["reviews"][0].update(reviewed_at_ms=500),
            lambda s: s["book"]["reviews"][0].update(reviewed_at_ms=False),
            lambda s: s["book"]["reviews"][0].update(sequence=2),
            lambda s: s["book"]["reviews"][0].update(sequence=True),
            lambda s: s["book"]["reviews"][2]["replacement"].update(object_id="f" * 32),
            lambda s: s["book"]["reviews"][3].update(replacement=None),
            lambda s: s["book"]["reviews"][4].update(decision="confirm"),
            lambda s: s["book"]["reviews"][2]["replacement"].update(input_ms=0),
            lambda s: s["book"]["reviews"][3]["replacement"].update(input_ms=81),
            lambda s: s["book"]["reviews"][4].update(reviewed_at_ms=0),
            lambda s: s["book"]["reviews"][6]["replacement"].update(input_ms=80),
            lambda s: s["book"]["reviews"][5].update(proposal_id=s["book"]["reviews"][0]["proposal_id"]),
             lambda s: s["book"]["reviews"][6]["replacement"].update(object_id=ALT_ID),
             lambda s: s["book"]["reviews"][7].update(decision="reject"),
            lambda s: s["book"]["evidence"][0].update(start_ms=500, end_ms=501),
            lambda s: s["book"]["evidence"][1].update(id=s["book"]["evidence"][0]["id"]),
        )
        for index, change in enumerate(changes):
            altered = copy.deepcopy(original)
            change(altered)
            with self.subTest(case=index), self.assertRaises(Failure):
                media._check_video(altered, ev, JOURNEY, ALT_ID)

    def test_expected_hashes_reject_missing_and_uppercase(self):
        valid = {"SHADOWPLAYER_FFMPEG_SHA256": "a" * 64, "SHADOWPLAYER_FFPROBE_SHA256": "b" * 64}
        self.assertEqual(media._expected_tools(valid, JOURNEY), {"ffmpeg": "a" * 64, "ffprobe": "b" * 64})
        for bad in (None, "A" * 64, "a" * 63):
            with self.subTest(bad=bad), self.assertRaises(Failure):
                media._expected_tools(dict(valid, SHADOWPLAYER_FFMPEG_SHA256=bad), JOURNEY)

    def test_process_uses_fixed_environment_no_shell_and_deadline(self):
        import time
        result = SimpleNamespace(returncode=0, stdout=b"{}", stderr=b"")
        with patch.object(media.subprocess, "run", return_value=result) as run:
            self.assertEqual(media._run(["/fixed/ffprobe"], {"HOME": "/synthetic"},
                                        time.monotonic() + 5, JOURNEY), b"{}")
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertEqual(run.call_args.kwargs["env"], {"HOME": "/synthetic"})
        self.assertLessEqual(run.call_args.kwargs["timeout"], 5)
        with patch.object(media.subprocess, "run") as run, self.assertRaises(Failure):
            media._run(["/fixed/ffprobe"], {}, time.monotonic() - 1, JOURNEY)
        run.assert_not_called()

    def test_fixed_synthetic_input_and_no_mixed_input(self):
        import time
        data = media._synthetic_frames()
        size = 64 * 48 + 2 * 32 * 24
        self.assertEqual(len(data), 2 * size)
        first, second = data[:size], data[size:]
        for frame, band in ((first, 96), (second, 108)):
            self.assertEqual(frame[0], 200)
            self.assertEqual(frame[8], 16)
            self.assertEqual(frame[16 * 64], band)
            self.assertEqual(frame[32 * 64], 16)
            self.assertEqual(frame[64 * 48:], bytes([128]) * (2 * 32 * 24))
        result = SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with patch.object(media.subprocess, "run", return_value=result) as run:
            media._run(["/fixed/ffmpeg"], {}, time.monotonic() + 5, JOURNEY, synthetic=True)
            self.assertEqual(run.call_args.kwargs["input"], data)
            self.assertNotIn("stdin", run.call_args.kwargs)
            run.reset_mock()
            with self.assertRaises(Failure):
                media._run(["/fixed/ffmpeg"], {}, time.monotonic() + 5, JOURNEY,
                           incoming=object(), synthetic=True)
            run.assert_not_called()

    def test_process_failure_and_timeout_are_closed(self):
        import time
        for result in (SimpleNamespace(returncode=1, stdout=b"", stderr=b""),
                       SimpleNamespace(returncode=0, stdout=b"", stderr=b"error"),
                       SimpleNamespace(returncode=0, stdout=b"x" * (media.PROBE_LIMIT + 1), stderr=b"")):
            with self.subTest(result=result), patch.object(media.subprocess, "run", return_value=result):
                with self.assertRaises(Failure):
                    media._run(["/fixed/ffmpeg"], {}, time.monotonic() + 5, JOURNEY)
        with patch.object(media.subprocess, "run", side_effect=media.subprocess.TimeoutExpired("fixed", 1)):
            with self.assertRaises(Failure):
                media._run(["/fixed/ffmpeg"], {}, time.monotonic() + 5, JOURNEY)

    def test_verify_rejects_other_home_before_io(self):
        ev = evidence()
        with self.assertRaises(Failure):
            media.verify_media(Path("/other"), ev, 100, JOURNEY)

    def test_verify_rejects_changed_knowledge(self):
        ev = evidence()
        repo = Mock()
        repo.games.return_value = [{"id": ev.game_id, "name": media.GAME_NAME}]
        repo.read.return_value = (3, {})
        with patch.object(media, "_unchanged_files"), patch.object(media, "_repository", return_value=repo):
            with self.assertRaises(Failure) as caught:
                media.verify_media(ev.home, ev, 100, JOURNEY)
        self.assertEqual(caught.exception.code, "media_knowledge")

    def test_knowledge_object_id_binds_exact_manual_record(self):
        game = "a" * 32
        domain = {"schema": "shadowplayer-knowledge-domain/1", "game_id": game,
                  "manual": {}, "catalogue": {}, "bindings": {}, "steps": []}
        row = SimpleNamespace(id="d" * 32, version=1, deleted=False,
                              values={"name": "Journey manual entry"})
        manual = SimpleNamespace(game_id=game, search=Mock(return_value=(row,)))
        knowledge_type = SimpleNamespace(from_dict=Mock(return_value=manual))
        self.assertEqual(media._knowledge_object_id(domain, game, JOURNEY, knowledge_type), row.id)
        manual.search.assert_called_once_with(include_deleted=True)
        knowledge_type.from_dict.assert_called_once_with(domain["manual"])
        for field, value in (("id", "invalid"), ("version", True), ("deleted", True),
                             ("values", {"name": "Other"})):
            old = getattr(row, field)
            setattr(row, field, value)
            with self.subTest(field=field), self.assertRaises(Failure):
                media._knowledge_object_id(domain, game, JOURNEY, knowledge_type)
            setattr(row, field, old)
        for altered in (dict(domain, game_id="b" * 32), dict(domain, schema="other")):
            with self.assertRaises(Failure):
                media._knowledge_object_id(altered, game, JOURNEY, knowledge_type)
        manual.search.return_value = (row, row)
        with self.assertRaises(Failure):
            media._knowledge_object_id(domain, game, JOURNEY, knowledge_type)


    def test_baseline_requires_unmodified_video(self):
        repo = Mock()
        repo.games.return_value = [{"id": "a" * 32, "name": media.GAME_NAME}]
        repo.read.side_effect = [(2, {}), (1, {})]
        with patch.object(media, "_repository", return_value=repo), self.assertRaises(Failure) as caught:
            media._baseline(Path("/synthetic/home"), JOURNEY)
        self.assertEqual(caught.exception.code, "media_baseline")


    def test_export_reloads_real_model_and_rejects_changed_evidence(self):
        import hashlib
        import sys

        source = Path(__file__).resolve().parents[3] / "src" / "python"
        with patch.object(sys, "path", [str(source), *sys.path]):
            from shadowplayer_worker.app import native_video as video

        ev = evidence()
        state = state_for(ev)

        def envelope(body):
            return video._canonical({"body": body, "sha256": video._digest(body)})

        def export(current):
            portable = video._portable(current)
            _, _, model = video._model(portable)
            return envelope({"format": "shadowplayer-video-v1", "game_id": ev.game_id,
                             "state": portable, "model_sha256": hashlib.sha256(model.to_bytes()).hexdigest()})

        data = export(state)
        media._check_export(data, state, ev, JOURNEY, video)
        body = video._json(data)["body"]
        for key, value in (("game_id", "f" * 32), ("format", "other"), ("model_sha256", "0" * 64)):
            altered = copy.deepcopy(body)
            altered[key] = value
            with self.subTest(key=key), self.assertRaises(Failure) as caught:
                media._check_export(envelope(altered), state, ev, JOURNEY, video)
            self.assertEqual(caught.exception.code, "media_export")

        outer = video._json(data)
        outer["sha256"] = "0" * 64
        with self.assertRaises(Failure) as caught:
            media._check_export(video._canonical(outer), state, ev, JOURNEY, video)
        self.assertEqual(caught.exception.code, "media_export")

        # A correctly rehashed export still needs two current, matching human truths.
        rejected = copy.deepcopy(state)
        rejected["book"]["reviews"][-1].update(decision="reject", replacement=None)
        with self.assertRaises(Failure) as caught:
            media._check_export(export(rejected), rejected, ev, JOURNEY, video)
        self.assertEqual(caught.exception.code, "media_export")

        invalid = copy.deepcopy(state)
        invalid["features"][0]["scope_id"] = "other"
        altered = copy.deepcopy(body)
        altered["state"] = video._portable(invalid)
        with self.assertRaises(ValueError):
            media._check_export(envelope(altered), invalid, ev, JOURNEY, video)


# OpenAI-Codex_journey_fixture_u
# OpenAI-Codex_JourneyExportAL
