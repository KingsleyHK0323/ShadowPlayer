"""Exercise one fixed first-party Practice dry start without external input.

OpenAI-Codex_Practice35
"""

from __future__ import annotations

from pathlib import Path
import sys
import time
import unittest


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app.practice_ui import PracticeRun
from shadowplayer_worker.app.scope_preview import _practice_model_digest
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.practice import practice_session, practice_target
from shadowplayer_worker.practice.practice_host import _DispatchPermit


DRY_START_INDEX = 0
TRAINING_START_INDEX = 0
GENERATION = 31
ROUND_ID = 7
BASE_REVISION = 0
TRAINING_ACTIONS = (-1,) * 12 + (0,) * 6


class _OfflineTarget:
    """Hold only the public first-party Practice frame state."""

    def __init__(self, group, index):
        self.state = practice_target._initial_state(group, index)


class _OfflineTransport:
    """Apply one admitted action to the first-party renderer state."""

    def __init__(self, group, index):
        self.target = _OfflineTarget(group, index)
        self.stopped = False
        self.sent_steps = []

    def is_alive(self):
        return not self.stopped

    def stop(self):
        self.stopped = True

    def send_step(self, frame_id, sequence, action, *, authorize):
        if authorize() is not True:
            raise RuntimeError("Practice authorization was rejected")
        permit = getattr(authorize, "_practice_dispatch_permit", None)
        if type(permit) is not _DispatchPermit:
            raise RuntimeError("Practice dispatch permit was unavailable")
        if not permit.admit(time.monotonic() + 1.0):
            raise RuntimeError("Practice dispatch was not admitted")
        if (frame_id != self.target.state.frame_id
                or sequence != frame_id + 1):
            raise RuntimeError("Practice step sequence was stale")

        next_state = practice_target._advanced_state(
            self.target.state, float(action), sequence,
        )
        if not permit.note_reply_received() or not permit.acknowledge():
            raise RuntimeError("Practice acknowledgement was rejected")
        self.target.state = next_state
        self.sent_steps.append((frame_id, sequence, action))
        return "finished" if sequence == practice_session.MAX_STEPS else "running"


def _manual_keyboard_policy():
    """Build a fixed labelled demo from a training start, separate from dry start 0."""
    target_state = practice_target._initial_state("training", TRAINING_START_INDEX)
    policy = PlayStyle()
    examples = []
    started_at_ms = 100_000

    for frame_id, action in enumerate(TRAINING_ACTIONS):
        image = practice_target.render_practice_frame(target_state)
        try:
            observation = practice_session.observe_frame(
                image,
                generation=GENERATION,
                frame_id=frame_id,
                captured_at_ms=started_at_ms + frame_id * 250,
            )
        finally:
            image.close()
        source = "manual_keyboard"
        timestamp = frame_id * 0.25
        examples.append((timestamp, observation.dx, observation.dy, action, source))
        policy.record(timestamp, observation.dx, observation.dy, action)
        target_state = practice_target._advanced_state(
            target_state, float(action), frame_id + 1,
        )

    if not policy.train():
        raise AssertionError("The fixed labelled demonstration did not train PlayStyle")
    return policy, tuple(examples)


class PracticeImitationDryRunTests(unittest.TestCase):
    def test_one_fixed_dry_start_completes_visibly_and_stops_without_support(self):
        self.assertEqual(
            practice_target.DRY_STARTS,
            practice_session.DRY_STARTS,
        )
        self.assertEqual(
            practice_target.TRAINING_STARTS,
            practice_session.TRAINING_STARTS,
        )
        dry_start = practice_session.DRY_STARTS[DRY_START_INDEX]
        training_start = practice_session.TRAINING_STARTS[TRAINING_START_INDEX]
        self.assertNotIn(dry_start, practice_session.TRAINING_STARTS)
        self.assertNotIn(dry_start, practice_session.EVALUATION_STARTS)
        self.assertNotEqual(dry_start, training_start)

        policy, examples = _manual_keyboard_policy()
        self.assertEqual(len(examples), len(TRAINING_ACTIONS))
        self.assertEqual({row[4] for row in examples}, {"manual_keyboard"})
        self.assertGreaterEqual(len({row[3] for row in examples}), 2)
        original_fingerprint = _practice_model_digest(policy)

        clock_value = [100.0]
        launch_groups = []
        transports = []
        displayed = []
        completed = []

        def launch_target(_session_id, group, index):
            launch_groups.append((group, index))
            transport = _OfflineTransport(group, index)
            transports.append(transport)
            return transport

        def scope_is_current(generation, host, target):
            return (
                generation == GENERATION
                and host.is_alive()
                and target is host.target
            )

        def display_frame(image, observation, candidate):
            signal_y = (
                132 if observation.frame_id == practice_session.MAX_STEPS
                else 18 + 14 * observation.frame_id
            )
            visible_signal = image.getpixel((dry_start, signal_y)) == practice_session.BALL_COLOR
            displayed.append((
                image.size, observation.frame_id, observation.dx,
                observation.dy, candidate.steps, visible_signal,
            ))
            return image.size == (480, 300) and visible_signal

        run = PracticeRun(
            practice_session,
            host_launcher=launch_target,
            identify_target=lambda host: host.target,
            validate_target=lambda host, target: target is host.target,
            capture_frame=lambda target: practice_target.render_practice_frame(target.state),
            scope_is_current=scope_is_current,
            on_ready=lambda _target: True,
            on_frame=display_frame,
            on_status=lambda _text: None,
            on_complete=completed.append,
            clock=lambda: clock_value[0],
            token_factory=lambda _size: "a" * 32,
        )

        self.assertTrue(run.launch(
            mode="imitate",
            group="dry",
            index=DRY_START_INDEX,
            source="manual_keyboard",
            generation=GENERATION,
            round_id=ROUND_ID,
            base_revision=BASE_REVISION,
            policy=policy,
        ))
        deadline = time.monotonic() + 10.0
        try:
            while run.phase not in {"complete", "stopped"}:
                run.poll()
                if run.phase == "ready":
                    self.assertTrue(run.authorize_first_frame())
                if run.needs_frame:
                    clock_value[0] += 0.250
                    self.assertTrue(run.request_frame())
                if time.monotonic() >= deadline:
                    self.fail("The fixed dry round did not finish within the test bound")
                time.sleep(0.001)
        finally:
            if run.phase not in {"complete", "stopped", "idle"}:
                run.stop("timeout", deliver_outcome=False)

        self.assertEqual(launch_groups, [("dry", DRY_START_INDEX)])
        self.assertEqual(len(transports), 1)
        self.assertTrue(transports[0].stopped)
        self.assertEqual(len(transports[0].sent_steps), practice_session.MAX_STEPS)
        self.assertEqual(
            tuple(step[1] for step in transports[0].sent_steps),
            tuple(range(1, practice_session.MAX_STEPS + 1)),
        )
        self.assertEqual(len(displayed), practice_session.MAX_STEPS + 1)
        self.assertTrue(all(frame[0] == (480, 300) and frame[5] for frame in displayed))
        self.assertEqual(displayed[-1][1], practice_session.MAX_STEPS)
        self.assertEqual(len(completed), 1)
        terminal = completed[0]
        self.assertEqual(run.phase, "complete")
        self.assertEqual(terminal.steps, practice_session.MAX_STEPS)
        self.assertEqual(terminal.result.reason, "complete")
        self.assertIs(terminal.result.success, True)
        self.assertEqual(terminal.result.distance, abs(displayed[-1][2]))
        self.assertLessEqual(terminal.result.distance, 32)
        self.assertEqual(_practice_model_digest(policy), original_fingerprint)
        self.assertEqual(_practice_model_digest(run._policy), original_fingerprint)

        unsupported = PlayStyle()
        for sample_index in range(12):
            unsupported.record(
                sample_index * 0.25,
                320,
                0.0,
                -1 if sample_index < 6 else 0,
            )
        self.assertTrue(unsupported.train())
        unsupported_state = practice_session.begin_session(
            generation=GENERATION,
            mode="imitate",
            started_at_ms=200_000,
            round_id=ROUND_ID + 1,
            base_revision=BASE_REVISION,
            source="manual_keyboard",
        )
        unsupported_target = practice_target._initial_state(
            "dry", DRY_START_INDEX,
        )
        unsupported_image = practice_target.render_practice_frame(unsupported_target)
        try:
            unsupported_observation = practice_session.observe_frame(
                unsupported_image,
                generation=GENERATION,
                frame_id=0,
                captured_at_ms=200_000,
            )
        finally:
            unsupported_image.close()
        unsupported_state = practice_session.observe_authorized_frame(
            unsupported_state,
            unsupported_observation,
            unsupported,
            now_ms=200_000,
        )
        self.assertEqual(unsupported_state.result.reason, "insufficient_support")
        self.assertIsNone(unsupported_state.pending)
        self.assertEqual(unsupported_state.steps, 0)


if __name__ == "__main__":
    unittest.main()
