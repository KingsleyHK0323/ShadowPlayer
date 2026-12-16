"""Offline synthetic Teach-to-Imitate package checks. OpenAI-Codex."""

from pathlib import Path
import sys
import tempfile
import unittest
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices.human_input import HumanInputTimeline
from shadowplayer_worker.learning.learning_package import load_package, save_package
from shadowplayer_worker.learning.play_style import PlayStyle


class TeachRecordingRoundTripTests(unittest.TestCase):
    def test_short_tap_teach_samples_train_export_reload_and_imitate_consistently(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        policy = PlayStyle()
        timestamp = 10.0

        first = timeline.sample(timestamp, 0, 100)
        policy.record(first.timestamp, first.dx, first.dy, first.action)
        policy.teach_quality = timeline.quality_summary

        aligned = []
        for index in range(24):
            key = "Right" if index < 12 else "Left"
            dx = (-80 if key == "Right" else 80) + (index % 3 - 1) * 2
            dy = 100 + index % 2
            timeline.record_key(key, True, timestamp + 0.01)
            timeline.record_key(key, False, timestamp + 0.02)
            if index == 0:
                timeline.record_key(key, True, timestamp + 0.025)
                timeline.record_key(key, False, timestamp + 0.03)
            timestamp += 0.04
            sample = timeline.sample(timestamp, dx, dy)
            aligned.append(sample)
            policy.record(sample.timestamp, sample.dx, sample.dy, sample.action)
            policy.teach_quality = timeline.quality_summary

        for offset, key in ((0.01, "Left"), (0.03, "Right")):
            timeline.record_key(key, True, timestamp + offset)
            timeline.record_key(key, False, timestamp + offset + 0.005)
        timestamp += 0.04
        ambiguous = timeline.sample(timestamp, 0, 100)
        policy.record(ambiguous.timestamp, ambiguous.dx, ambiguous.dy, ambiguous.action)
        policy.teach_quality = timeline.quality_summary

        self.assertEqual(timeline.event_count, 54)
        self.assertEqual(timeline.sample_count, 26)
        self.assertEqual(policy.sample_count, 26)
        self.assertEqual([sample.action for sample in aligned], [1] * 12 + [-1] * 12)
        self.assertEqual(ambiguous.action, 0)
        self.assertEqual(timeline.quality_summary, {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 26,
            "direction_labels": 24,
            "merged_short_press_intervals": 1,
            "merged_short_press_extra_taps": 1,
            "ambiguous_skipped_intervals": 1,
        })
        self.assertTrue(policy.train())

        probes = ((-80, 100), (80, 100), (0, 100))
        trained_prediction = tuple(policy.predict(dx, dy) for dx, dy in probes)
        self.assertEqual(trained_prediction, (1, -1, None))

        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "synthetic-teach.zip"
            save_package(policy, package)
            source_hash = hashlib.sha256(package.read_bytes()).hexdigest()
            restored = load_package(package)
            self.assertEqual(restored.trained_samples(), policy.trained_samples())
            self.assertEqual(restored.teach_quality, timeline.quality_summary)
            imitated_prediction = tuple(restored.predict(dx, dy) for dx, dy in probes)
            self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), source_hash)

        self.assertEqual(imitated_prediction, trained_prediction)
        timeline.clear()
        self.assertEqual((timeline.event_count, timeline.sample_count), (0, 0))
        self.assertEqual(timeline.quality_summary["observations"], 0)
        policy.clear()
        self.assertIsNone(policy.teach_quality)


class FilteredTeachingRoundTripTests(unittest.TestCase):
    def test_filtered_rows_train_and_reload_without_filling_gaps(self):
        from shadowplayer_worker.devices.human_input import HumanInputTimeline
        from shadowplayer_worker.practice.visual_play import _teach_sample_label, _SupplementRound
        from shadowplayer_worker.teaching.teach_rounds import (
            RoundState, prepare_round_append, commit_round_append, undo_round_append,
        )
        timeline = HumanInputTimeline()
        timeline.activate()
        supplement = _SupplementRound(1, 0)
        policy = PlayStyle()
        for i in range(16):
            t = 10 + i * 0.025
            if i in (3, 4, 5):
                for offset, key in ((0.001, "Left"), (0.010, "Right")):
                    timeline.record_key(key, True, t + offset)
                    timeline.record_key(key, False, t + offset + 0.004)
            elif i % 2:
                timeline.record_key("Right", True, t + 0.001)
                timeline.record_key("Right", False, t + 0.005)
            else:
                timeline.record_key("Left", True, t + 0.001)
                timeline.record_key("Left", False, t + 0.005)
            sample = timeline.sample(t + 0.020, -80 if i % 2 else 80, 100 + i)
            label = _teach_sample_label(sample, None, ("Keyboard",), (), 0, False, 0)
            if label is None:
                supplement.omit_observation()
            else:
                action, source = label
                supplement.append(sample.timestamp, sample.dx, sample.dy, action, source)
                policy.record(sample.timestamp, sample.dx, sample.dy, action)
        self.assertEqual((timeline.sample_count, len(supplement.rows), supplement.omitted_count),
                         (16, 13, 3))
        self.assertEqual(supplement.segment_starts, [0, 3])
        empty = RoundState(0, PlayStyle(), None, ())
        plan = prepare_round_append(empty, supplement.outcome("complete"), True)
        committed = commit_round_append(empty, plan)
        self.assertEqual(len(committed.state.examples), 13)
        self.assertEqual(undo_round_append(committed.state, committed.undo_token).examples, ())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.zip"
            save_package(committed.state.play_style, path)
            restored = load_package(path)
            self.assertEqual(restored.trained_samples(), committed.state.play_style.trained_samples())

class TeachRouteBoundaryTests(unittest.TestCase):
    def test_ordinary_and_supplement_exclude_three_ambiguous_intervals(self):
        from types import SimpleNamespace
        from shadowplayer_worker.practice.visual_play import (
            _TeachDemonstrationHandoff, _SupplementRound, _teach_sample_label,
        )
        for count, supplement_mode in ((12, False), (10, True)):
            with self.subTest(supplement=supplement_mode):
                timeline = HumanInputTimeline()
                timeline.activate()
                policy = PlayStyle()
                handoff = _TeachDemonstrationHandoff()
                supplement = _SupplementRound(1, 0)
                for index in range(count):
                    t = 20 + index * 0.025
                    if index in (3, 4, 5):
                        keys = ("Right", "Left") if index == 4 else ("Left", "Right")
                        for offset, key in zip((0.001, 0.010), keys):
                            timeline.record_key(key, True, t + offset)
                            timeline.record_key(key, False, t + offset + 0.004)
                    elif index:
                        key = "Right" if index % 2 else "Left"
                        timeline.record_key(key, True, t + 0.001)
                        timeline.record_key(key, False, t + 0.005)
                    sample = timeline.sample(t + 0.020, 0, 100)
                    label = _teach_sample_label(sample, None, ("Keyboard",), (), 0, False, 0)
                    if supplement_mode:
                        if label is None:
                            supplement.omit_observation()
                        else:
                            supplement.append(sample.timestamp, sample.dx, sample.dy, *label)
                    else:
                        handoff.observe(None if label is None else label[1])
                        if label is not None:
                            policy.record(sample.timestamp, sample.dx, sample.dy, label[0])
                if supplement_mode:
                    result = supplement.outcome("complete")
                    self.assertEqual((len(result.rows), result.omitted_count), (7, 3))
                    self.assertEqual(result.segment_starts, (0, 3))
                    for row in result.rows:
                        policy.record(*row)
                else:
                    calls = []
                    def receive(updated, rows, source, **metadata):
                        calls.append((rows, metadata))
                    self.assertTrue(handoff.publish(SimpleNamespace(mode="Teach"), policy,
                                                    receive, "manual_keyboard", completed=True))
                    self.assertFalse(handoff.publish(SimpleNamespace(mode="Teach"), policy,
                                                     receive, "manual_keyboard", completed=True))
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(calls[0][1]["segment_starts"], (0, 3))
                    self.assertEqual(calls[0][1]["omitted_count"], 3)
                    self.assertEqual(policy.sample_count, 9)
                self.assertFalse(policy.train())
                self.assertEqual(timeline.quality_summary["ambiguous_skipped_intervals"], 3)

    def test_filtered_rows_preserve_v4_and_v5_without_fabricating_quality(self):
        from shadowplayer_worker.learning.learning_package import (
            load_learning_project_bytes, prepare_package_preview,
        )
        from shadowplayer_worker.practice.visual_play import _SupplementRound
        from shadowplayer_worker.teaching.teach_rounds import (
            RoundState, prepare_round_append, commit_round_append,
        )
        supplement = _SupplementRound(1, 0)
        for i in range(25):
            if i == 12:
                supplement.omit_observation()
            else:
                action = -1 if i % 2 else 1
                supplement.append(10 + i * 0.025, action * 80, 100 + i,
                                  action, "manual_keyboard")
        state = RoundState(0, PlayStyle(), None, ())
        state = commit_round_append(state, prepare_round_append(
            state, supplement.outcome("complete"), True)).state
        v4 = prepare_package_preview(state.play_style, source_category="manual_keyboard",
                                     consent_scope="this_local_export_only")
        restored_v4 = load_learning_project_bytes(v4.data)
        self.assertEqual(restored_v4.trained_samples(), state.play_style.trained_samples())
        self.assertIsNone(restored_v4.teach_quality)
        sources = tuple(item.source_category for item in state.examples)
        v5 = prepare_package_preview(
            state.play_style, source_category="manual_keyboard",
            consent_scope="this_local_export_only", sample_sources=sources,
            temporal_policy=state.temporal_policy, temporal_indices=tuple(range(len(sources))),
        )
        restored_v5 = load_learning_project_bytes(v5.data)
        self.assertEqual(restored_v5.trained_samples(), state.play_style.trained_samples())
        self.assertEqual(restored_v5.temporal_model.to_dict(), state.temporal_policy.to_dict())
        self.assertEqual(restored_v5.temporal_model.to_dict()["segments"], [0] * 12 + [1] * 12)

    def test_legacy_callback_cannot_drop_gap_metadata(self):
        from types import SimpleNamespace
        from shadowplayer_worker.practice.visual_play import _TeachDemonstrationHandoff
        handoff = _TeachDemonstrationHandoff()
        policy = PlayStyle()
        policy.record(0, 0, 100, 0)
        handoff.observe("manual_keyboard")
        handoff.observe(None)
        calls = []
        def legacy(updated, rows, source, *, completed):
            calls.append(rows)
        with self.assertRaises(ValueError):
            handoff.publish(SimpleNamespace(mode="Teach"), policy, legacy,
                            "manual_keyboard", completed=True)
        self.assertFalse(handoff.publish(SimpleNamespace(mode="Teach"), policy, legacy,
                                         "manual_keyboard", completed=True))
        self.assertEqual(calls, [])
        handoff.clear_observations()
        self.assertEqual(handoff.counts, (0, 0, 0))

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
