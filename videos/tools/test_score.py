"""Pure caption timing and readability regressions for score.py."""

import unittest

import score

# OpenAI-Codex_film44_audio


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


if __name__ == "__main__":
    unittest.main()
