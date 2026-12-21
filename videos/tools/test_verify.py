"""Offline standard-library checks for WebVTT verification.

Author: OpenAI-Codex_candidate_quality_review
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from verify import VerificationError, _check_vtt, _event_failure_details, _event_summary, _safe_failure


class WebVttChecks(unittest.TestCase):
    def check_text(self, value: str | bytes, duration: float = 5.0) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "captions.vtt"
            path.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))
            return _check_vtt(path, duration)

    def assert_rejected(self, value: str | bytes, duration: float = 5.0) -> None:
        with self.assertRaises(VerificationError):
            self.check_text(value, duration)

    def test_two_cues_from_hosted_failure_sample(self) -> None:
        sample = (
            "WEBVTT\n\n1\n00:00:00.120 --> 00:00:02.984\n"
            "A move is worth teaching when it is hard to\n\n"
            "2\n00:00:02.984 --> 00:00:03.844\nrepeat by hand.\n"
        )
        result = self.check_text(sample)
        self.assertEqual(result["cueCount"], 2)
        self.assertAlmostEqual(float(result["firstCue"]), 0.120)
        self.assertAlmostEqual(float(result["lastCueEnd"]), 3.844)

    def test_cues_without_trailing_newline_or_with_blank_tail(self) -> None:
        base = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nVisible caption."
        self.assertEqual(self.check_text(base)["cueCount"], 1)
        self.assertEqual(self.check_text(base + "\n\n\n")["cueCount"], 1)

    def test_bom_crlf_and_header_metadata(self) -> None:
        sample = (
            "\ufeffWEBVTT\r\nKind: captions\r\nLanguage: en\r\n\r\n"
            "00:00:00.000 --> 00:00:01.000\r\nCaption.\r\n"
        )
        result = self.check_text(sample)
        self.assertEqual(result["cueCount"], 1)

    def test_touching_cues_and_optional_identifier(self) -> None:
        sample = (
            "WEBVTT\n\nfirst\n00:00:00.000 --> 00:00:01.000\nOne.\n\n"
            "00:00:01.000 --> 00:00:02.000\nTwo."
        )
        self.assertEqual(self.check_text(sample)["cueCount"], 2)

    def test_valid_note_style_and_region_blocks_are_not_cues(self) -> None:
        sample = (
            "WEBVTT\n\nNOTE editorial note\n00:00:00.000 --> 00:00:04.000\nignored\n\n"
            "STYLE\n::cue {\n color: white;\n}\n\nREGION\nid:captions\n\n"
            "00:00:01.000 --> 00:00:02.000\nReal cue.\n"
        )
        self.assertEqual(self.check_text(sample)["cueCount"], 1)

    def test_comment_only_document_has_no_cues(self) -> None:
        self.assert_rejected("WEBVTT\n\nNOTE this is not a cue\n00:00:00.000 --> 00:00:01.000\ntext\n")
        self.assert_rejected("WEBVTT\n\nNOTE\n00:00:00.000 --> 00:00:01.000\ncomment text\n")

    def test_empty_cue_text_is_rejected(self) -> None:
        self.assert_rejected("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n")

    def test_cue_beyond_duration_is_rejected(self) -> None:
        self.assert_rejected("WEBVTT\n\n00:00:04.000 --> 00:00:06.000\nToo late.\n", duration=5.0)

    def test_overlapping_cues_are_rejected(self) -> None:
        self.assert_rejected(
            "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nFirst.\n\n"
            "00:00:01.999 --> 00:00:03.000\nSecond.\n"
        )

    def test_non_increasing_cues_are_rejected(self) -> None:
        self.assert_rejected(
            "WEBVTT\n\n00:00:02.000 --> 00:00:03.000\nLater.\n\n"
            "00:00:01.000 --> 00:00:01.500\nEarlier.\n"
        )

    def test_invalid_timestamp_and_mixed_malformed_block_are_rejected(self) -> None:
        self.assert_rejected("WEBVTT\n\n00:00:60.000 --> 00:01:01.000\nInvalid seconds.\n")
        self.assert_rejected(
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nGood.\n\n"
            "bad cue\n00:00:01.000 ---> 00:00:02.000\nMalformed.\n"
        )

    def test_malformed_cue_identifier_is_rejected(self) -> None:
        self.assert_rejected("WEBVTT\n\ninvalid --> identifier\n00:00:00.000 --> 00:00:01.000\nCue.\n")

    def test_second_timestamp_requires_blank_separator(self) -> None:
        self.assert_rejected("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nCaption.\n00:00:01.000 --> 00:00:02.000\nSecond cue without separator.\n")

    def test_unrecognized_mixed_block_is_rejected(self) -> None:
        self.assert_rejected("WEBVTT\n\nunknown block\nordinary text\n\n00:00:00.000 --> 00:00:01.000\nCue.\n")

    def test_failure_text_redacts_paths_and_secret_values(self) -> None:
        failure = _safe_failure(VerificationError("Invalid input D:\\private\\caption.vtt token=do-not-show"))
        self.assertNotIn("D:\\private", failure)
        self.assertNotIn("caption.vtt", failure)
        self.assertNotIn("do-not-show", failure)
        self.assertLessEqual(len(failure), 260)
        self.assertNotIn("secret-value", _safe_failure(VerificationError("Invalid codec: secret-value")))
        self.assertNotIn("credential-value", _safe_failure(VerificationError("Authorization: Bearer credential-value")))
        for unsafe in ("Bearer confidential-value", "file /private/user/caption.vtt", ":: raw instruction", "##[run arbitrary command]"):
            safe = _safe_failure(VerificationError(unsafe))
            self.assertNotIn("confidential-value", safe)
            self.assertNotIn("/private/user", safe)
            self.assertNotIn("raw instruction", safe)
            self.assertNotIn("run arbitrary command", safe)


class EventDiagnosticChecks(unittest.TestCase):
    def test_summary_is_bounded_to_three_events_and_maps_zero_based_scenes(self) -> None:
        scenes = [
            {"from": 0, "durationInFrames": 60},
            {"from": 60, "durationInFrames": 120},
            {"from": 180, "durationInFrames": 120},
            {"from": 300, "durationInFrames": 60},
        ]
        events = [
            {"start": 0.5, "end": 1.5, "duration": 1.0},
            {"start": 2.0, "end": 3.0, "duration": 1.0},
            {"start": 3.5, "end": 4.0, "duration": 0.5},
            {"start": 5.25, "end": 5.75, "duration": 0.5},
        ]
        summary = _event_summary(events, scenes, 6.0)
        self.assertEqual(
            summary,
            "events=4; first=start,end,duration s [0.500,1.500,1.000;2.000,3.000,1.000;3.500,4.000,0.500]; scenes0=[0,1,2,3]",
        )

    def test_numeric_details_survive_safe_failure_without_untrusted_fields(self) -> None:
        scenes = [{"from": 0, "durationInFrames": 300}]
        event = {
            "start": 0.5,
            "end": 6.0,
            "duration": 5.5,
            "filename": "private-user-film.mp4",
            "log": "2026-12-21 Bearer confidential-value",
        }
        summary = _event_summary([event], scenes, 10.0)
        failure = _safe_failure(VerificationError(f"Freeze of at least 5s detected; {summary}"))
        self.assertIn("events=1", failure)
        self.assertIn("0.500,6.000,5.500", failure)
        self.assertIn("scenes0=[0]", failure)
        self.assertNotIn("private-user-film", failure)
        self.assertNotIn("2026-12-21", failure)
        self.assertNotIn("confidential-value", failure)

    def test_nonfinite_and_malformed_event_measurements_are_rejected(self) -> None:
        scenes = [{"from": 0, "durationInFrames": 300}]
        for field in ("start", "end", "duration"):
            for invalid in (float("nan"), float("inf"), float("-inf"), True, "0.5"):
                with self.subTest(field=field, invalid=repr(invalid)):
                    event = {"start": 0.0, "end": 1.0, "duration": 1.0}
                    event[field] = invalid
                    with self.assertRaises(VerificationError):
                        _event_summary([event], scenes, 10.0)
        self.assertEqual(
            _event_failure_details([{"start": float("nan"), "end": 1.0, "duration": 1.0}], scenes, 10.0),
            "events=1; numeric details unavailable",
        )
        with self.assertRaises(VerificationError):
            _event_summary([], scenes, float("nan"))
        with self.assertRaises(VerificationError):
            _event_summary([], scenes, 10.0, 0)
        for event in (
            {"start": -0.1, "end": 1.0, "duration": 1.1},
            {"start": 2.0, "end": 1.0, "duration": 1.0},
            {"start": 0.0, "end": 1.0, "duration": 0.0},
            {"start": 0.0, "end": 11.0, "duration": 11.0},
            {"start": 0.0, "end": 5.0, "duration": 0.5},
        ):
            with self.subTest(event=event):
                with self.assertRaises(VerificationError):
                    _event_summary([event], scenes, 10.0)


if __name__ == "__main__":
    unittest.main()
