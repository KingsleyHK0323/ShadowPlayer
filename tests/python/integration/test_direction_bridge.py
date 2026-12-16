"""Cross-module regression for a taught keyboard direction and one-step gate.

This test uses synthetic teaching features and an in-memory action adapter.
It never calls a Windows API or sends real input.
OpenAI-Codex
"""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.scope_preview import (
    Target,
    build_selected_window_action_context,
    keyboard_direction_suggestion_from_prediction,
)
from shadowplayer_worker.app.window_action_ui import OneDirectionActionPanel
from shadowplayer_worker.devices.window_action import (
    Direction,
    OutcomeCode,
    OutcomeStatus,
    WindowActionGate,
)
from shadowplayer_worker.devices.window_geometry import (
    MonitorGeometry,
    WindowGeometry,
    make_window_geometry,
)
from shadowplayer_worker.teaching.visual_teaching import (
    CHROMA_VALUE_COUNT,
    LUMA_VALUE_COUNT,
    VisualExample,
    VisualFeature,
    VisualTeachingModel,
)


class _Clock:
    def __init__(self, value: float) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


class _FakeActionAdapter:
    """Implement only the pure action port consumed by WindowActionGate."""

    def __init__(self, target) -> None:
        self.target = target
        self.focus_requests = 0
        self.key_posts: list[tuple[Direction, bool]] = []

    def _application_is_foreground(self, _application_pid: int) -> bool:
        return True

    def _target_is_current(self, target) -> bool:
        return target == self.target

    def _target_scope_is_uncovered(self, target, source_rect) -> bool:
        return target == self.target and source_rect == (13, 17, 93, 77)

    def _request_target_foreground(self, target) -> bool:
        self.focus_requests += 1
        return target == self.target

    def _target_is_foreground(self, target) -> bool:
        return target == self.target

    def _post_direction(self, target, direction: Direction, pressed: bool) -> bool:
        if target != self.target:
            return False
        self.key_posts.append((direction, pressed))
        return True


def _teaching_examples() -> tuple[VisualExample, ...]:
    signal_luma = tuple(48 if index % 2 == 0 else 72 for index in range(LUMA_VALUE_COUNT))
    other_luma = tuple(72 if index % 2 == 0 else 48 for index in range(LUMA_VALUE_COUNT))
    chroma = (0,) * CHROMA_VALUE_COUNT
    signal = VisualFeature(
        luma_grid=signal_luma,
        chroma_grid=chroma,
        aspect_ratio_milli=1000,
        mean_luminance_q255=60,
        contrast_q255=12,
    )
    other = VisualFeature(
        luma_grid=other_luma,
        chroma_grid=chroma,
        aspect_ratio_milli=1000,
        mean_luminance_q255=60,
        contrast_q255=12,
    )
    region = (0.2, 0.2, 0.8, 0.8)
    return (
        VisualExample(1, signal, 1, "Signal", 0, 1, -1.0, region, "keyboard"),
        VisualExample(2, signal, 1, "Signal", 100, 1, -1.0, region, "keyboard"),
        VisualExample(3, other, 2, "Other", 200, 1, 1.0, region, "keyboard"),
        VisualExample(4, other, 2, "Other", 300, 1, 1.0, region, "keyboard"),
    )


def _make_flow(now: float = 500.0):
    clock = _Clock(now)
    examples = _teaching_examples()
    model = VisualTeachingModel.fit(examples)
    prediction = model.observe(0, examples[0].feature, action_source="keyboard")
    token = object()
    suggestion = keyboard_direction_suggestion_from_prediction(
        prediction, token, token, "keyboard",
    )
    if suggestion is None:
        raise AssertionError("The trained keyboard prediction should satisfy the bridge contract")

    monitor = MonitorGeometry(1, (0, 0, 1920, 1080), True)
    geometry = make_window_geometry(
        client_size=(120, 90),
        client_origin=(40, 50),
        client_end=(160, 140),
        dpi=96,
        monitor_handle=1,
        monitor_bounds=(0, 0, 1920, 1080),
        topology=(monitor,),
    )
    target = Target(
        handle=101,
        pid=202,
        thread=303,
        title="Synthetic selected window",
        kind="SyntheticWindowClass",
        size=(120, 90),
        geometry=geometry,
    )
    frame = SimpleNamespace(size=(80, 60))
    source_rect = (13, 17, 93, 77)
    masks = ((2, 3, 8, 10),)
    context = build_selected_window_action_context(
        target,
        frame,
        source_rect,
        target.size,
        masks,
        scope_generation=7,
        frame_id=11,
        captured_at=now,
        direction=Direction.LEFT,
        application_pid=404,
    )
    context_slot = [context]
    suggestion_slot = [suggestion]
    adapter = _FakeActionAdapter(context.target)
    gate = WindowActionGate(clock=clock)
    revocations = []
    clears = []

    def context_provider(direction):
        current = context_slot[0]
        if current is None or direction is not current.direction:
            return None
        return current

    def clear_observation() -> bool:
        clears.append(True)
        context_slot[0] = None
        suggestion_slot[0] = None
        return True

    panel = OneDirectionActionPanel(
        gate,
        adapter,
        context_provider=context_provider,
        keyboard_suggestion_provider=lambda: suggestion_slot[0],
        revoke_capabilities=lambda current: revocations.append(current) is None,
        clear_observation=clear_observation,
    )
    return (
        clock, prediction, suggestion, context, adapter, panel,
        revocations, clears, context_slot, suggestion_slot,
    )


class DirectionBridgeIntegrationTests(unittest.TestCase):
    def test_real_teaching_prediction_uses_offset_crop_context_and_one_key_pair(self) -> None:
        (_, prediction, suggestion, context, adapter, panel, revocations,
         clears, context_slot, suggestion_slot) = _make_flow()

        self.assertEqual(prediction.status, "supported")
        self.assertIs(type(prediction.action), float)
        self.assertEqual(prediction.action, -1.0)
        self.assertGreaterEqual(prediction.action_support_count, 2)
        self.assertIs(type(suggestion.action), int)
        self.assertEqual(suggestion.action, -1)
        self.assertIs(type(context.target.geometry), WindowGeometry)
        self.assertEqual(context.source_rect, (13, 17, 93, 77))
        self.assertEqual(context.masks, ((15, 20, 21, 27),))

        prompt = panel.prepare_keyboard_suggestion()
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt.direction, Direction.LEFT)
        self.assertEqual(prompt.default_button, "Cancel")
        outcome = panel.confirm(prompt, True)

        self.assertEqual(outcome.status, OutcomeStatus.QUEUED)
        self.assertEqual(outcome.code, OutcomeCode.QUEUED_TO_TARGET)
        self.assertEqual(adapter.focus_requests, 1)
        self.assertEqual(
            adapter.key_posts,
            [(Direction.LEFT, True), (Direction.LEFT, False)],
        )
        self.assertEqual(revocations, [context])
        self.assertEqual(clears, [True])
        self.assertIsNone(context_slot[0])
        self.assertIsNone(suggestion_slot[0])
        self.assertEqual(
            panel.last_message,
            "Windows accepted the fixed key messages for the selected window. The game may ignore them.",
        )

    def test_cancelled_suggestion_clears_without_posting(self) -> None:
        (_, _, _, _, adapter, panel, revocations, clears,
         context_slot, suggestion_slot) = _make_flow()
        prompt = panel.prepare_keyboard_suggestion()
        self.assertIsNotNone(prompt)

        outcome = panel.cancel(prompt)

        self.assertEqual(outcome.status, OutcomeStatus.REJECTED)
        self.assertEqual(outcome.code, OutcomeCode.CANCELLED)
        self.assertEqual(adapter.key_posts, [])
        self.assertEqual(adapter.focus_requests, 0)
        self.assertEqual(len(revocations), 1)
        self.assertEqual(clears, [True])
        self.assertIsNone(context_slot[0])
        self.assertIsNone(suggestion_slot[0])

    def test_revoked_or_expired_prompt_never_posts(self) -> None:
        (clock, _, _, _, adapter, panel, _, clears,
         context_slot, suggestion_slot) = _make_flow()
        revoked_prompt = panel.prepare_keyboard_suggestion()
        self.assertIsNotNone(revoked_prompt)
        panel.invalidate()
        revoked_outcome = panel.confirm(revoked_prompt, True)

        self.assertEqual(revoked_outcome.status, OutcomeStatus.REJECTED)
        self.assertEqual(adapter.key_posts, [])
        self.assertEqual(adapter.focus_requests, 0)
        self.assertEqual(clears, [True])
        self.assertIsNone(context_slot[0])
        self.assertIsNone(suggestion_slot[0])

        (clock, _, _, _, adapter, panel, _, clears,
         context_slot, suggestion_slot) = _make_flow()
        expired_prompt = panel.prepare_keyboard_suggestion()
        self.assertIsNotNone(expired_prompt)
        clock.value += 10.1
        expired_outcome = panel.confirm(expired_prompt, True)

        self.assertEqual(expired_outcome.status, OutcomeStatus.REJECTED)
        self.assertIn(expired_outcome.code, (OutcomeCode.EXPIRED, OutcomeCode.CONTEXT_CHANGED))
        self.assertEqual(adapter.key_posts, [])
        self.assertEqual(adapter.focus_requests, 0)
        self.assertEqual(clears, [True])
        self.assertIsNone(context_slot[0])
        self.assertIsNone(suggestion_slot[0])


if __name__ == "__main__":
    unittest.main()
