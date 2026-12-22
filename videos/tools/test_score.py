"""Pure caption timing and readability regressions for score.py."""

import json
import math
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import score

# OpenAI-Codex_film44_audio
# OpenAI-Codex_Website03


class ScoreCaptionTests(unittest.TestCase):
    def test_sentence_segmenter_does_not_cut_at_ten_words(self):
        sentence = (
            "The patient coach reviews each practice session and compares its actions "
            "with saved examples before recommending another careful attempt."
        )
        self.assertGreater(len(sentence.split()), 10)
        self.assertEqual(score._segments(sentence), [sentence])
        self.assertEqual(score._caption_segments("Review."), ["Review."])
        self.assertEqual(
            score._segments("Review the result. Practice one step at a time."),
            ["Review the result.", "Practice one step at a time."],
        )

    def test_long_caption_phrases_are_balanced_without_losing_words(self):
        caption = (
            "Review the evidence, compare the recorded practice, and choose the next "
            "useful action based on observed results."
        )
        segments = score._caption_segments(caption)
        self.assertGreater(len(segments), 1)
        self.assertTrue(all(len(segment) <= 88 for segment in segments))
        self.assertTrue(all(len(segment.split()) >= 2 for segment in segments))
        self.assertEqual(" ".join(segments).split(), caption.split())

    def test_vtt_wrap_uses_two_readable_lines(self):
        caption = (
            "The learning workspace stores reviewed examples beside every practice session."
        )
        lines = score._wrap_caption(caption).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(len(line) <= 44 for line in lines))
        self.assertEqual(" ".join(lines), caption)

    def test_scheduled_caption_cues_last_at_least_one_second_without_overlap(self):
        anchors = [("Review.", 10_000, 20_000), ("Practice.", 30_000, 40_000)]
        scheduled = score._schedule_caption_intervals(anchors, 120_000)
        self.assertEqual([cue[0] for cue in scheduled], ["Review.", "Practice."])
        for _, start, end in scheduled:
            self.assertGreaterEqual(end - start, score.SAMPLE_RATE)
            self.assertGreaterEqual(start, 0)
            self.assertLessEqual(end, 120_000)
        self.assertLessEqual(scheduled[0][2], scheduled[1][1])

    def test_scheduling_refuses_a_scene_too_short_for_minimum_cues(self):
        anchors = [("Review.", 10_000, 20_000), ("Practice.", 30_000, 40_000)]
        with self.assertRaises(score.ScoreError):
            score._schedule_caption_intervals(anchors, 80_000)

    def test_caption_minimum_duration_rounds_up_to_a_beat(self):
        intervals = [("First.", 1_000, 10_000), ("Second.", 20_000, 30_000)]
        self.assertEqual(score._caption_required_frames(intervals, 120.0), 120)

    def test_trailer_caption_intervals_share_the_scene_without_overlap(self):
        scene = {"id": "trailer-card", "caption": "A brighter path. Built for practice."}
        intervals = score._caption_intervals(scene, 180_000)
        self.assertEqual(len(intervals), 2)
        self.assertEqual(intervals[0][1], 0)
        self.assertEqual(intervals[0][2], intervals[1][1])
        self.assertEqual(intervals[1][2], 180_000)


class ScoreMixOutputTests(unittest.TestCase):
    def test_four_audio_films_share_one_mix_path_and_hero_has_no_audio(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            work = Path(temporary_directory)
            audio_slugs = sorted(score.SOFT_SLUGS | {"03-trailer"})
            self.assertEqual(len(audio_slugs), 4)
            mix_paths = [score._outputs(work, slug)["mix.wav"] for slug in audio_slugs]
            self.assertEqual(mix_paths, [work / "mix.wav"] * 4)
            self.assertEqual(set(score._outputs(work, "05-hero")), {"timeline.json"})

    def test_filter_has_one_post_normalization_minus_12_db_stage(self):
        values = {
            "input_i": -20.0,
            "input_tp": -2.0,
            "input_lra": 3.0,
            "input_thresh": -30.0,
            "target_offset": 5.0,
        }
        total_samples = 384
        audio_filter = score._normalized_mix_filter(values, total_samples)
        loudnorm_position = audio_filter.index("loudnorm=")
        volume_position = audio_filter.index("volume=")
        trim_position = audio_filter.index("atrim=")
        self.assertEqual(audio_filter.count("loudnorm="), 1)
        self.assertEqual(audio_filter.count("volume="), 1)
        self.assertIn("volume=-12dB:precision=double,", audio_filter)
        self.assertLess(loudnorm_position, volume_position)
        self.assertLess(volume_position, trim_position)
        self.assertIn("aresample=48000,apad=whole_len=384", audio_filter)
        self.assertTrue(audio_filter.endswith("atrim=end_sample=384"))
        amplitude_ratio = 10 ** (score.MIX_OUTPUT_ATTENUATION_DB / 20)
        self.assertAlmostEqual(amplitude_ratio, 0.251188643150958, places=12)
        self.assertAlmostEqual(20 * math.log10(amplitude_ratio), -12.0, places=12)
        self.assertLess(0.5 * amplitude_ratio, 0.5)

    def test_normalize_runs_analysis_then_one_attenuated_stereo_pcm_pass(self):
        total_samples = 384
        analysis = {
            "input_i": "-20.0",
            "input_tp": "-2.0",
            "input_lra": "3.0",
            "input_thresh": "-30.0",
            "target_offset": "5.0",
        }
        output = {"input_i": "-14.0", "output_i": "-15.0", "output_tp": "-1.5"}
        calls = []

        def fake_ffmpeg(arguments, label):
            calls.append((arguments, label))
            if label == "loudness analysis":
                return SimpleNamespace(stderr=json.dumps(analysis))
            destination = Path(arguments[-1])
            with wave.open(str(destination), "wb") as normalized:
                normalized.setnchannels(2)
                normalized.setsampwidth(2)
                normalized.setframerate(score.SAMPLE_RATE)
                normalized.writeframes(bytes(total_samples * 2 * 2))
            return SimpleNamespace(stderr=json.dumps(output))

        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            destination = directory / "mix.wav"
            with patch.object(score, "_ffmpeg", side_effect=fake_ffmpeg) as ffmpeg:
                score._normalize(directory / "source.wav", destination, total_samples, "ffmpeg")
            self.assertEqual(ffmpeg.call_count, 2)
            self.assertEqual(
                [label for _, label in calls],
                ["loudness analysis", "two-pass loudness normalization"],
            )
            arguments = calls[1][0]
            audio_filter = arguments[arguments.index("-af") + 1]
            self.assertEqual(audio_filter.count("volume=-12dB:precision=double"), 1)
            self.assertLess(audio_filter.index("loudnorm="), audio_filter.index("volume="))
            self.assertLess(audio_filter.index("volume="), audio_filter.index("atrim="))
            self.assertEqual(arguments[arguments.index("-ac") + 1], "2")
            self.assertEqual(arguments[arguments.index("-ar") + 1], str(score.SAMPLE_RATE))
            self.assertEqual(arguments[arguments.index("-c:a") + 1], "pcm_s16le")
            with wave.open(str(destination), "rb") as result:
                self.assertEqual(result.getnchannels(), 2)
                self.assertEqual(result.getnframes(), total_samples)
                self.assertEqual(result.getframerate(), score.SAMPLE_RATE)

    def test_wav_validator_rejects_mono_and_wrong_sample_length(self):
        def write_wave(path, channels, frames):
            with wave.open(str(path), "wb") as output:
                output.setnchannels(channels)
                output.setsampwidth(2)
                output.setframerate(score.SAMPLE_RATE)
                output.writeframes(bytes(frames * channels * 2))

        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            mono = directory / "mono.wav"
            short = directory / "short.wav"
            write_wave(mono, 1, 384)
            write_wave(short, 2, 383)
            with self.assertRaises(score.ScoreError):
                score._validate_normalized_wav(mono, 384)
            with self.assertRaises(score.ScoreError):
                score._validate_normalized_wav(short, 384)

    def test_aac_copy_and_fallback_use_the_shared_attenuated_mix_input(self):
        render_path = Path(__file__).with_name("render.mjs")
        render_source = render_path.read_text(encoding="utf-8")
        self.assertEqual(render_source.count('"-c:a", "aac"'), 2)
        self.assertIn('"-i", visualFile, "-i", audioFile', render_source)
        self.assertIn('secondPass.push("-i", audioFile)', render_source)
        self.assertIn('audioFile: score.mixFile', render_source)
        self.assertIn('"-map", "0:v:0", "-map", "1:a:0"', render_source)
        self.assertIn('secondPass.push("-map", "1:a:0")', render_source)
        self.assertNotIn("volume=", render_source)
        self.assertNotIn("loudnorm=", render_source)


if __name__ == "__main__":
    unittest.main()
