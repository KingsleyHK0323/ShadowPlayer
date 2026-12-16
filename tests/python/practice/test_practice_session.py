"""Offline tests for the first-party practice session state machine.

OpenAI-Codex_beta_practice_session
B17 regression updates: OpenAI-Codex
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.practice.practice_session import (
    BALL_COLOR,
    DRY_STARTS,
    EVALUATION_STARTS,
    MAX_FRAME_AGE_MS,
    MAX_SESSION_MS,
    MAX_STEPS,
    PADDLE_COLOR,
    TRAINING_STARTS,
    PracticeError,
    accept_ack,
    begin_session,
    observe_authorized_frame,
    observe_frame,
    prepare_manual_step,
    stop_session,
)
from shadowplayer_worker.teaching.teach_rounds import RoundState, prepare_round_append


def make_frame(frame_id, paddle_x=240, ball_x=240, *, radius=9, extra_ball=None):
    image = Image.new("RGB", (480, 300), "#101820")
    draw = ImageDraw.Draw(image)
    ball_y = 132 if frame_id == MAX_STEPS else 18 + 14 * frame_id
    draw.ellipse(
        (ball_x - radius, ball_y - radius, ball_x + radius, ball_y + radius),
        fill=BALL_COLOR,
    )
    if extra_ball is not None:
        extra_x, extra_y = extra_ball
        draw.ellipse(
            (extra_x - 9, extra_y - 9, extra_x + 9, extra_y + 9),
            fill=BALL_COLOR,
        )
    draw.rectangle(
        (paddle_x - 32, 268, paddle_x + 32, 279), fill=PADDLE_COLOR,
    )
    return image


def observe(frame_id, *, generation=3, captured_at_ms, paddle_x=240, ball_x=240):
    return observe_frame(
        make_frame(frame_id, paddle_x, ball_x),
        generation=generation,
        frame_id=frame_id,
        captured_at_ms=captured_at_ms,
    )


def apply_action(paddle_x, action):
    return max(32, min(448, paddle_x + round(16 * action)))


class ReasonPolicy:
    def __init__(self, actions):
        self.actions = tuple(actions)
        self.calls = []

    def predict_supported_with_reason(self, dx, dy):
        self.calls.append((dx, dy))
        return self.actions[len(self.calls) - 1], "supported"

    def predict_supported(self, *_args):
        raise AssertionError("The reason API should be used when available")

    def predict(self, *_args):
        raise AssertionError("Unsupported legacy prediction must not be used")


class UncertainPolicy:
    def __init__(self, reason="conflicting_actions"):
        self.reason = reason
        self.calls = []

    def predict_supported_with_reason(self, dx, dy):
        self.calls.append((dx, dy))
        return None, self.reason

    def predict_supported(self, *_args):
        raise AssertionError("There must be no fallback prediction")

    def predict(self, *_args):
        raise AssertionError("There must be no teacher or legacy fallback")


def run_teach_round(*, success=True, source="manual_pointer", landing_distance=None):
    started = 2_000
    state = begin_session(
        generation=5, mode="teach", started_at_ms=started,
        round_id=22, base_revision=4, source=source,
    )
    paddle_x = 300
    ball_x = (
        300 + landing_distance
        if landing_distance is not None else 300 if success else 380
    )
    for frame_id in range(MAX_STEPS):
        now = started + frame_id * 250
        frame_observation = observe(
            frame_id, generation=5, captured_at_ms=now,
            paddle_x=paddle_x, ball_x=ball_x,
        )
        state = observe_authorized_frame(
            state, frame_observation, now_ms=now,
        )
        self_action = -1 if frame_id % 2 == 0 else 1.0
        state = prepare_manual_step(state, self_action, now_ms=now)
        proposal = state.pending
        state = accept_ack(state, proposal.sequence, now_ms=now)
        paddle_x = apply_action(paddle_x, proposal.action)

    final_time = started + MAX_STEPS * 250
    final = observe(
        MAX_STEPS, generation=5, captured_at_ms=final_time,
        paddle_x=paddle_x, ball_x=ball_x,
    )
    state = observe_authorized_frame(state, final, now_ms=final_time)
    return state


class PracticeFrameTests(unittest.TestCase):
    def test_frozen_start_groups_have_only_the_declared_partition(self):
        self.assertEqual(TRAINING_STARTS, (
            40, 440, 72, 408, 104, 376, 136, 344, 168, 312, 200, 280, 232, 248, 240,
            36, 436, 68, 404, 100, 372, 132, 340, 164, 308, 196, 276, 228, 244, 235,
            44, 444, 76, 412, 108, 380, 140, 348, 172, 316, 204, 284, 236, 252, 245,
        ))
        self.assertEqual(DRY_STARTS, (
            48, 432, 88, 392, 123, 357, 156, 324, 176, 304,
            207, 273, 217, 263, 101, 379, 143, 337, 190, 290,
        ))
        self.assertEqual(EVALUATION_STARTS, (
            55, 425, 84, 396, 115, 365, 152, 328, 181, 299,
            213, 267, 223, 257, 95, 385, 146, 334, 193, 287,
        ))
        self.assertEqual(len(TRAINING_STARTS), 45)
        self.assertEqual(len(DRY_STARTS), 20)
        self.assertEqual(len(EVALUATION_STARTS), 20)
        self.assertEqual(len(set(TRAINING_STARTS)), 45)
        self.assertEqual(len(set(DRY_STARTS)), 20)
        self.assertEqual(len(set(EVALUATION_STARTS)), 20)
        self.assertTrue(set(TRAINING_STARTS).isdisjoint(DRY_STARTS))
        self.assertTrue(set(TRAINING_STARTS).isdisjoint(EVALUATION_STARTS))
        self.assertTrue(set(DRY_STARTS).isdisjoint(EVALUATION_STARTS))

    def test_parser_uses_visible_offsets_and_exact_landing_geometry(self):
        first = observe_frame(
            make_frame(0, paddle_x=240, ball_x=200),
            generation=2, frame_id=0, captured_at_ms=500,
        )
        self.assertEqual((first.dx, first.dy), (-40, 255.5))
        landing = observe_frame(
            make_frame(18, paddle_x=448, ball_x=470),
            generation=2, frame_id=18, captured_at_ms=1_000,
        )
        self.assertEqual((landing.dx, landing.dy), (22, 141.5))

    def test_parser_recovers_right_edge_paddle_center_after_one_pixel_clip(self):
        observation = observe_frame(
            make_frame(0, paddle_x=448, ball_x=448),
            generation=1, frame_id=0, captured_at_ms=10,
        )
        self.assertEqual(observation.dx, 0)

    def test_parser_rejects_missing_duplicate_wrong_shape_and_transparent_markers(self):
        missing = Image.new("RGB", (480, 300), "black")
        with self.assertRaises(PracticeError):
            observe_frame(missing, generation=1, frame_id=0, captured_at_ms=0)

        duplicate = make_frame(0, extra_ball=(40, 40))
        with self.assertRaises(PracticeError):
            observe_frame(duplicate, generation=1, frame_id=0, captured_at_ms=0)

        malformed = make_frame(0, radius=8)
        with self.assertRaises(PracticeError):
            observe_frame(malformed, generation=1, frame_id=0, captured_at_ms=0)

        transparent = make_frame(0).convert("RGBA")
        transparent.putalpha(128)
        with self.assertRaises(PracticeError):
            observe_frame(transparent, generation=1, frame_id=0, captured_at_ms=0)

    def test_parser_rejects_wrong_dimensions_and_wrong_frame_height(self):
        with self.assertRaises(PracticeError):
            observe_frame(
                Image.new("RGB", (479, 300)),
                generation=1, frame_id=0, captured_at_ms=0,
            )
        with self.assertRaises(PracticeError):
            observe_frame(
                make_frame(1), generation=1, frame_id=0, captured_at_ms=0,
            )

    def test_generated_observation_is_bound_to_its_values(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=100,
            round_id=1, base_revision=0,
        )
        observation = observe(0, captured_at_ms=100, ball_x=280)
        for forged in (
            replace(observation, dx=-40),
            replace(observation, dx=999),
            replace(observation, generation=4),
            replace(observation, frame_id=1, dy=241.5),
            replace(observation, captured_at_ms=101),
        ):
            with self.subTest(forged=forged):
                with self.assertRaises(PracticeError):
                    observe_authorized_frame(state, forged, now_ms=100)

        forged_state = replace(state, steps=1)
        with self.assertRaises(PracticeError):
            stop_session(forged_state, "stop", now_ms=100)


class PracticeSessionTests(unittest.TestCase):
    def test_preview_is_one_frame_read_only_and_returns_a_supported_suggestion(self):
        state = begin_session(
            generation=3, mode="preview", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        policy = ReasonPolicy((0.5,))
        frame = observe(0, captured_at_ms=1_000, ball_x=250)
        state = observe_authorized_frame(state, frame, policy, now_ms=1_000)
        self.assertIsNone(state.pending)
        self.assertTrue(state.result is not None)
        self.assertEqual(state.result.reason, "preview")
        self.assertEqual(state.result.suggestion, 0.5)
        self.assertEqual(state.steps, 0)
        self.assertEqual(len(policy.calls), 1)
        with self.assertRaises(PracticeError):
            prepare_manual_step(state, 1, now_ms=1_000)

    def test_imitation_stops_without_teacher_fallback_when_support_is_unknown(self):
        state = begin_session(
            generation=3, mode="imitate", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        policy = UncertainPolicy()
        frame = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, frame, policy, now_ms=1_000)
        self.assertIsNone(state.pending)
        self.assertEqual(state.result.reason, "conflicting_actions")
        self.assertEqual(state.steps, 0)
        self.assertEqual(len(policy.calls), 1)

    def test_imitation_requires_one_supported_action_and_lands_on_final_visible_frame(self):
        started = 1_000
        actions = tuple(-1 if index % 2 == 0 else 1 for index in range(MAX_STEPS))
        policy = ReasonPolicy(actions)
        state = begin_session(
            generation=3, mode="imitate", started_at_ms=started,
            round_id=7, base_revision=2,
        )
        paddle_x = 300
        ball_x = 300
        for frame_id in range(MAX_STEPS):
            now = started + frame_id * 250
            frame = observe(
                frame_id, captured_at_ms=now,
                paddle_x=paddle_x, ball_x=ball_x,
            )
            state = observe_authorized_frame(state, frame, policy, now_ms=now)
            proposal = state.pending
            self.assertEqual(proposal.frame_id, frame_id)
            self.assertEqual(proposal.sequence, frame_id + 1)
            self.assertEqual(proposal.action, actions[frame_id])
            state = accept_ack(state, proposal.sequence, now_ms=now)
            paddle_x = apply_action(paddle_x, proposal.action)

        now = started + MAX_STEPS * 250
        final = observe(
            MAX_STEPS, captured_at_ms=now,
            paddle_x=paddle_x, ball_x=ball_x,
        )
        state = observe_authorized_frame(state, final, policy, now_ms=now)
        self.assertIsNone(state.pending)
        self.assertEqual(state.steps, MAX_STEPS)
        self.assertEqual(state.result.reason, "complete")
        self.assertTrue(state.result.success)
        self.assertEqual(state.result.distance, 0)
        self.assertEqual(state.result.elapsed_ms, MAX_STEPS * 250)
        self.assertIsNone(state.outcome)
        self.assertEqual(policy.calls[0], (0, 255.5))
        self.assertEqual(len(policy.calls), MAX_STEPS)

    def test_teach_labels_keep_action_types_source_and_pass_existing_append_validation(self):
        state = run_teach_round()
        self.assertTrue(state.result.success)
        self.assertEqual(state.result.reason, "complete")
        self.assertTrue(state.outcome.completed)
        self.assertEqual(state.outcome.reason, "complete")
        self.assertEqual(len(state.outcome.rows), MAX_STEPS)
        self.assertEqual(state.outcome.rows[0][0], 0.0)
        self.assertEqual(type(state.outcome.rows[0][3]), int)
        self.assertEqual(type(state.outcome.rows[1][3]), float)
        self.assertEqual(set(state.outcome.sample_sources), {"manual_pointer"})

        snapshot = RoundState(4, PlayStyle(), None, ())
        plan = prepare_round_append(snapshot, state.outcome, False)
        self.assertTrue(plan.committable)
        self.assertTrue(plan.state.play_style.ready)

    def test_interrupted_teach_outcome_is_inspect_only(self):
        state = begin_session(
            generation=5, mode="teach", started_at_ms=2_000,
            round_id=22, base_revision=4, source="manual_keyboard",
        )
        frame = observe(0, generation=5, captured_at_ms=2_000)
        state = observe_authorized_frame(state, frame, now_ms=2_000)
        state = prepare_manual_step(state, -1, now_ms=2_000)
        state = accept_ack(state, state.pending.sequence, now_ms=2_000)
        state = stop_session(state, "focus", now_ms=2_050)
        self.assertFalse(state.result.success)
        self.assertFalse(state.outcome.completed)
        self.assertEqual(state.outcome.reason, "focus")
        self.assertEqual(len(state.outcome.rows), 1)
        plan = prepare_round_append(
            RoundState(4, PlayStyle(), None, ()), state.outcome, False,
        )
        self.assertFalse(plan.committable)
        self.assertEqual(plan.state.play_style.sample_count, 0)

    def test_failed_landing_is_not_trainable(self):
        state = run_teach_round(success=False)
        self.assertFalse(state.result.success)
        self.assertEqual(state.result.reason, "miss")
        self.assertFalse(state.outcome.completed)
        self.assertEqual(state.outcome.reason, "stop")
        plan = prepare_round_append(
            RoundState(4, PlayStyle(), None, ()), state.outcome, False,
        )
        self.assertFalse(plan.committable)
        self.assertEqual(plan.state.play_style.sample_count, 0)

    def test_landing_distance_32_completes_and_33_misses_with_inspect_only_rows(self):
        caught = run_teach_round(landing_distance=32)
        missed = run_teach_round(landing_distance=33)

        self.assertEqual(caught.result.distance, 32)
        self.assertTrue(caught.result.success)
        self.assertTrue(caught.outcome.completed)
        self.assertEqual(caught.outcome.reason, "complete")
        self.assertEqual(len(caught.outcome.rows), MAX_STEPS)

        self.assertEqual(missed.result.distance, 33)
        self.assertEqual(missed.result.reason, "miss")
        self.assertFalse(missed.result.success)
        self.assertEqual(missed.steps, MAX_STEPS)
        self.assertFalse(missed.outcome.completed)
        self.assertEqual(missed.outcome.reason, "stop")
        self.assertEqual(len(missed.outcome.rows), MAX_STEPS)
        plan = prepare_round_append(
            RoundState(4, PlayStyle(), None, ()), missed.outcome, False,
        )
        self.assertFalse(plan.committable)
        self.assertEqual(plan.state.play_style.sample_count, 0)

    def test_duplicate_unsubmitted_frame_and_capture_interval_are_rejected(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        first = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, first, now_ms=1_000)
        duplicate = observe(0, captured_at_ms=1_300)
        with self.assertRaises(PracticeError):
            observe_authorized_frame(state, duplicate, now_ms=1_300)

        state = prepare_manual_step(state, 0, now_ms=1_000)
        state = accept_ack(state, 1, now_ms=1_000)
        too_soon = observe(1, captured_at_ms=1_249)
        with self.assertRaises(PracticeError):
            observe_authorized_frame(state, too_soon, now_ms=1_249)

    def test_observation_and_action_rate_limits_allow_exactly_250ms(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        first = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, first, now_ms=1_000)
        state = prepare_manual_step(state, 0, now_ms=1_000)
        state = accept_ack(state, 1, now_ms=1_000)
        next_frame = observe(1, captured_at_ms=1_250)
        state = observe_authorized_frame(state, next_frame, now_ms=1_250)
        state = prepare_manual_step(state, 1, now_ms=1_250)
        self.assertEqual(state.pending.sequence, 2)

    def test_action_limit_is_independent_from_the_observation_limit(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        first = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, first, now_ms=1_000)
        state = prepare_manual_step(state, 0, now_ms=1_001)
        state = accept_ack(state, 1, now_ms=1_001)

        next_frame = observe(1, captured_at_ms=1_250)
        state = observe_authorized_frame(state, next_frame, now_ms=1_250)
        with self.assertRaises(PracticeError):
            prepare_manual_step(state, 1, now_ms=1_250)

    def test_stale_wrong_generation_duplicate_ack_and_out_of_order_ack_are_rejected(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        stale = observe(0, captured_at_ms=1_000)
        with self.assertRaises(PracticeError):
            observe_authorized_frame(state, stale, now_ms=1_501)

        wrong_generation = observe(0, generation=4, captured_at_ms=1_000)
        with self.assertRaises(PracticeError):
            observe_authorized_frame(state, wrong_generation, now_ms=1_000)

        frame = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, frame, now_ms=1_000)
        state = prepare_manual_step(state, 1, now_ms=1_000)
        with self.assertRaises(PracticeError):
            accept_ack(state, 2, now_ms=1_000)
        accepted = accept_ack(state, 1, now_ms=1_000)
        with self.assertRaises(PracticeError):
            accept_ack(accepted, 1, now_ms=1_000)

    def test_session_deadline_and_ack_deadline_stop_without_training(self):
        state = begin_session(
            generation=3, mode="imitate", started_at_ms=10_000,
            round_id=1, base_revision=0,
        )
        frame = observe(0, captured_at_ms=10_000 + MAX_SESSION_MS + 1)
        state = observe_authorized_frame(
            state, frame, ReasonPolicy((1,)),
            now_ms=10_000 + MAX_SESSION_MS + 1,
        )
        self.assertEqual(state.result.reason, "timeout")
        self.assertIsNone(state.pending)

        teach = begin_session(
            generation=3, mode="teach", started_at_ms=20_000,
            round_id=2, base_revision=0,
        )
        frame = observe(0, captured_at_ms=20_000)
        teach = observe_authorized_frame(teach, frame, now_ms=20_000)
        teach = prepare_manual_step(teach, 1, now_ms=20_000)
        with self.assertRaises(PracticeError):
            accept_ack(teach, 1, now_ms=20_000 + MAX_FRAME_AGE_MS + 1)

    def test_invalid_action_and_nonmonotonic_clock_are_rejected(self):
        state = begin_session(
            generation=3, mode="teach", started_at_ms=1_000,
            round_id=1, base_revision=0,
        )
        frame = observe(0, captured_at_ms=1_000)
        state = observe_authorized_frame(state, frame, now_ms=1_000)
        with self.assertRaises(PracticeError):
            prepare_manual_step(state, True, now_ms=1_000)
        with self.assertRaises(PracticeError):
            prepare_manual_step(state, 1.01, now_ms=1_000)
        state = prepare_manual_step(state, 0, now_ms=1_000)
        with self.assertRaises(PracticeError):
            accept_ack(state, 1, now_ms=999)


if __name__ == "__main__":
    unittest.main(verbosity=2)
# Layout: OpenAI-Codex_layout_architect
