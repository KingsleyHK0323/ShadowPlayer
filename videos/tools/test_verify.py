"""Offline standard-library checks for WebVTT verification.

Author: OpenAI-Codex_candidate_quality_review
Modified by: OpenAI-Codex_Website02
"""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from verify import (
    AUDIO_LUFS_MAX,
    AUDIO_LUFS_MIN,
    PUBLIC_VIDEO_IDS,
    SLUGS,
    _parse_integrated_lufs,
    _validate_audio_streams,
    _validate_integrated_lufs,
    VerificationError,
    _check_vtt,
    _embedded_watermark_code,
    _event_failure_details,
    _event_summary,
    _safe_failure,
    _score_watermark_samples,
    _parse_args,
    _visible_mark_contrast,
    _visible_mark_summary,
    _validate_watermark_report,
    _watermark_cli_exit_code,
    _watermark_grid_sample,
    _watermark_sample_indices,
)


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


class IntegratedLoudnessChecks(unittest.TestCase):
    def test_accepts_target_and_inclusive_boundaries(self) -> None:
        self.assertEqual(_validate_integrated_lufs(-28.0, "clip.mp4"), -28.0)
        self.assertEqual(_validate_integrated_lufs(-27.0, "clip.mp4"), -27.0)
        self.assertEqual(_validate_integrated_lufs(-26.0, "clip.mp4"), -26.0)
        self.assertEqual((AUDIO_LUFS_MIN, AUDIO_LUFS_MAX), (-28.0, -26.0))

    def test_rejects_old_mix_level_and_values_outside_the_gain_target(self) -> None:
        for value in (-16.0, -15.0, -14.0, -28.01, -29.0, -25.99, -25.0):
            with self.subTest(value=value):
                with self.assertRaises(VerificationError):
                    _validate_integrated_lufs(value, "clip.mp4")

    def test_rejects_nonfinite_and_invalid_measurements(self) -> None:
        for value in (float("nan"), float("inf"), float("-inf"), None, "invalid"):
            with self.subTest(value=value):
                with self.assertRaises(VerificationError):
                    _validate_integrated_lufs(value, "clip.mp4")

    def test_measurement_parser_rejects_missing_silence_and_nonfinite_output(self) -> None:
        for report in ("", "ebur128 produced no integrated result", "I: -inf LUFS", "I: +inf LUFS", "I: nan LUFS"):
            with self.subTest(report=report):
                with self.assertRaises(VerificationError):
                    _parse_integrated_lufs(report, "clip.mp4")

    def test_audio_films_reject_missing_non_aac_and_duplicate_audio(self) -> None:
        audio_slugs = tuple(slug for slug in SLUGS if slug != "05-hero")
        for slug in audio_slugs:
            with self.subTest(slug=slug):
                _validate_audio_streams(slug, [{"codec_name": "aac"}], "clip.mp4")
                with self.assertRaises(VerificationError):
                    _validate_audio_streams(slug, [], "clip.mp4")
                with self.assertRaises(VerificationError):
                    _validate_audio_streams(slug, [{"codec_name": "mp3"}], "clip.mp4")
                with self.assertRaises(VerificationError):
                    _validate_audio_streams(slug, [{"codec_name": "aac"}, {"codec_name": "aac"}], "clip.mp4")

    def test_hero_audio_stream_remains_forbidden(self) -> None:
        _validate_audio_streams("05-hero", [], "hero.mp4")
        with self.assertRaises(VerificationError):
            _validate_audio_streams("05-hero", [{"codec_name": "aac"}], "hero.mp4")

    def test_measurement_parser_uses_the_final_ffmpeg_integrated_value(self) -> None:
        report = "I: -15.0 LUFS" + chr(10) + "I: -27.0 LUFS"
        self.assertEqual(_parse_integrated_lufs(report, "clip.mp4"), -27.0)


class FrameWatermarkChecks(unittest.TestCase):
    @staticmethod
    def full_frame(signs: tuple[int, ...], bottom: int) -> bytes:
        width = 1920
        height = 1080
        frame = bytearray([bottom]) * (width * height)
        for index, sign in enumerate(signs):
            cell_y, cell_x = divmod(index, 30)
            left = cell_x * 64
            top = cell_y * 64
            top_left = 255 if sign > 0 else 0
            top_right = 0 if sign > 0 else 255
            bottom_left = top_right
            bottom_right = top_left
            for offset in range(32):
                top_row = (top + offset) * width + left
                bottom_row = (top + 32 + offset) * width + left
                frame[top_row:top_row + 32] = bytes([top_left]) * 32
                frame[top_row + 32:top_row + 64] = bytes([top_right]) * 32
                frame[bottom_row:bottom_row + 32] = bytes([bottom_left]) * 32
                frame[bottom_row + 32:bottom_row + 64] = bytes([bottom_right]) * 32
        return bytes(frame)

    def test_sha256_code_uses_public_id_and_unpadded_decimal_index(self) -> None:
        public_id = "SP44-01"
        actual = _embedded_watermark_code(public_id, rows=1, columns=12)
        expected = tuple(
            1 if hashlib.sha256(f"ShadowPlayer/KingsleyHK0323/{public_id}/v1/{index}".encode("utf-8")).digest()[0] & 1 else -1
            for index in range(12)
        )
        self.assertEqual(actual, expected)
        codes = [_embedded_watermark_code(candidate) for candidate in PUBLIC_VIDEO_IDS]
        self.assertEqual(len(set(codes)), 5)

    def test_full_1080p_positive_pattern_ignores_bottom_56_sentinel_rows(self) -> None:
        signs = _embedded_watermark_code("SP44-01")
        frame_bottom_zero = self.full_frame(signs, 0)
        frame_bottom_sentinel = self.full_frame(signs, 255)
        expected = tuple(255.0 * sign for sign in signs)
        observed = _watermark_grid_sample(frame_bottom_zero)
        self.assertEqual(len(observed), 30 * 16)
        self.assertEqual(observed, expected)
        self.assertEqual(_watermark_grid_sample(frame_bottom_sentinel), observed)
        report = _score_watermark_samples([observed] * 9, {"SP44-01": signs, "opposite": tuple(-sign for sign in signs)})
        self.assertEqual(report["detectedId"], "SP44-01")
        self.assertEqual(report["sampleCount"], 9)

    def test_full_1080p_negative_pattern_scores_opposite_code(self) -> None:
        signs = _embedded_watermark_code("SP44-02")
        inverted = tuple(-sign for sign in signs)
        frame = self.full_frame(inverted, 73)
        observed = _watermark_grid_sample(frame)
        self.assertEqual(observed, tuple(-255.0 * sign for sign in signs))
        report = _score_watermark_samples([observed] * 9, {"positive": signs, "negative": inverted})
        self.assertEqual(report["detectedId"], "negative")

    def test_reader_scores_all_five_candidates_and_refuses_flat_or_ambiguous_frames(self) -> None:
        codebooks = {public_id: _embedded_watermark_code(public_id) for public_id in PUBLIC_VIDEO_IDS}
        target = codebooks["SP44-03"]
        samples = [tuple(1.25 * sign for sign in target) for _ in range(15)]
        result = _score_watermark_samples(samples, codebooks)
        self.assertEqual(result["status"], "identified")
        self.assertEqual(result["detectedId"], "SP44-03")
        self.assertGreaterEqual(float(result["score"]), 0.12)
        self.assertGreaterEqual(float(result["margin"]), 0.06)
        self.assertEqual(result["winnerSamples"], 15)

        flat = _score_watermark_samples([tuple(0.0 for _ in target)] * 15, codebooks)
        self.assertEqual(flat["status"], "unknown")
        self.assertIsNone(flat["detectedId"])
        self.assertEqual(flat["reason"], "weak-signal")

        ambiguous = _score_watermark_samples([samples[0]] * 9, {"first": target, "duplicate": target})
        self.assertEqual(ambiguous["status"], "unknown")
        self.assertEqual(ambiguous["reason"], "ambiguous-codebook")

    def test_reader_refuses_insufficient_empty_nonfinite_and_invalid_inputs(self) -> None:
        signs = _embedded_watermark_code("SP44-04", rows=1, columns=4)
        observations = tuple(float(sign) for sign in signs)
        short = _score_watermark_samples([observations] * 8, {"candidate": signs})
        self.assertEqual(short["status"], "unknown")
        self.assertEqual(short["reason"], "insufficient-samples")
        with self.assertRaises(VerificationError):
            _score_watermark_samples([], {"candidate": signs})
        with self.assertRaises(VerificationError):
            _score_watermark_samples([(float("nan"),) + observations[1:]] * 9, {"candidate": signs})
        with self.assertRaises(VerificationError):
            _embedded_watermark_code("unknown")

    def valid_shard_report(self) -> dict[str, object]:
        public_id = "SP44-01"
        candidate_scores = [
            {"id": candidate, "score": 0.8 if candidate == public_id else (0.1 if candidate == "SP44-02" else -0.1)}
            for candidate in PUBLIC_VIDEO_IDS
        ]
        frame_indices = _watermark_sample_indices(60)
        return {
            "metrics": {
                "thresholds": {"watermarkGrid": {"rows": 16, "columns": 30, "cellPixels": 64, "scoredHeight": 1024, "ignoredBottomPixels": 56}},
                "media": {
                    "mp4": {"frames": 60},
                    "watermarkReadback": {
                        "mp4": {
                            "passed": True,
                            "expectedId": public_id,
                            "identity": {
                                "status": "identified", "detectedId": public_id, "topCandidateId": public_id,
                                "sampleCount": 15, "score": 0.8, "margin": 0.7, "winnerSamples": 15,
                                "candidateScores": candidate_scores,
                            },
                            "sampleFrameIndices": list(frame_indices),
                            "visibleK": {
                                "passed": True, "expectedVisible": True, "status": "visible", "sampleCount": 15,
                                "visibleSamples": 15, "requiredVisibleSamples": 4,
                            },
                        }
                    },
                },
            }
        }

    def test_shard_report_requires_real_top_candidate_and_bounded_winner_count(self) -> None:
        report = self.valid_shard_report()
        _validate_watermark_report(report, "01-tour")
        identity = report["metrics"]["media"]["watermarkReadback"]["mp4"]["identity"]
        identity["winnerSamples"] = 16
        with self.assertRaises(VerificationError):
            _validate_watermark_report(report, "01-tour")
        identity["winnerSamples"] = 15
        identity["topCandidateId"] = "SP44-02"
        with self.assertRaises(VerificationError):
            _validate_watermark_report(report, "01-tour")

    def test_shard_report_rejects_impossible_correlation_values(self) -> None:
        report = self.valid_shard_report()
        identity = report["metrics"]["media"]["watermarkReadback"]["mp4"]["identity"]
        identity["score"] = 1.000001
        identity["margin"] = 0.7
        identity["candidateScores"][0]["score"] = 1.000001
        with self.assertRaises(VerificationError):
            _validate_watermark_report(report, "01-tour")
        report = self.valid_shard_report()
        identity = report["metrics"]["media"]["watermarkReadback"]["mp4"]["identity"]
        identity["margin"] = 2.000001
        with self.assertRaises(VerificationError):
            _validate_watermark_report(report, "01-tour")

    def test_logo_presence_uses_multiple_samples_and_hero_absence(self) -> None:
        visible = _visible_mark_summary([20.0, 19.0, 18.0, 17.0] + [0.0] * 11, True)
        self.assertTrue(visible["passed"])
        self.assertEqual(visible["visibleSamples"], 4)
        absent = _visible_mark_summary([0.0] * 15, False)
        self.assertTrue(absent["passed"])
        intermittent = _visible_mark_summary([20.0, 20.0, 20.0] + [0.0] * 12, True)
        self.assertFalse(intermittent["passed"])

    def test_logo_mask_contrast_is_bounded_to_given_region(self) -> None:
        frame = bytes([210, 190, 20, 30, 220, 200, 10, 40])
        contrast = _visible_mark_contrast(frame, (0, 1, 4, 5), (2, 3, 6, 7), width=4, height=2, region=(0, 0, 4, 2))
        self.assertEqual(contrast, 180.0)
        with self.assertRaises(VerificationError):
            _visible_mark_contrast(frame, (0,), (3,), width=4, height=2, region=(1, 0, 4, 2))

    def test_watermark_samples_are_even_unique_and_include_exact_ends(self) -> None:
        indices = _watermark_sample_indices(901)
        self.assertEqual(len(indices), 15)
        self.assertEqual(indices[0], 0)
        self.assertEqual(indices[-1], 900)
        self.assertEqual(len(set(indices)), 15)
        with self.assertRaises(VerificationError):
            _watermark_sample_indices(8)

    def test_read_id_cli_is_single_file_and_unknown_result_is_nonzero(self) -> None:
        arguments = _parse_args(["read-id", "clip.mp4"])
        self.assertEqual(arguments.command, "read-id")
        self.assertEqual(arguments.path, "clip.mp4")
        self.assertEqual(_watermark_cli_exit_code({"status": "identified", "detectedId": "SP44-01"}), 0)
        self.assertNotEqual(_watermark_cli_exit_code({"status": "unknown", "detectedId": None}), 0)


if __name__ == "__main__":
    unittest.main()
