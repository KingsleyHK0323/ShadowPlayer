"""Synthetic Teach, ZIP v5 and Imitate checks. OpenAI-Codex_SourceCode02."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices as devices
from shadowplayer_worker.devices.human_input import HumanInputTimeline
from shadowplayer_worker.devices.linux_inputs import LinuxJoystickBackend
from shadowplayer_worker.learning.learning_package import (
    LearningPackage, aggregate_source_categories, load_learning_project_bytes, prepare_package_preview,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.practice.visual_play import (
    UnsupportedImitationAction, _SupplementRound, _control_contributor_sources,
    _record_teach_input_evidence, _teach_sample_label, resolve_imitation_action,
)
from shadowplayer_worker.teaching.teach_rounds import (
    RoundState, commit_round_append, prepare_round_append,
)


POSES = ((-120, 100), (0, 100), (120, 100))
UNSEEN_POSE = (240, 100)
REPEATS = 4
# Mouse and touchpad share one setting and one source category.
POINTER_SETTINGS = (
    (devices.SOURCE_SHARED_POINTER, "mouse", None),
    (devices.SOURCE_TOUCHSCREEN, "touch", None),
    (devices.SOURCE_STYLUS, "pen", 0.5),
)


class SyntheticSlot:
    """Inject the same reading at the WinMM API or Linux slot boundary."""

    def __init__(self):
        self.reading = None

    def joy_get_num_devs(self):
        return 1

    def joy_get_pos_ex(self, slot):
        if slot != 0:
            raise AssertionError("The adapter requested an unconfigured slot")
        return self.reading

    def open_slot(self, slot):
        if slot != 0:
            raise AssertionError("The adapter requested an unconfigured slot")
        return self

    def poll(self):
        return self.reading

    def close(self):
        self.reading = None


def keyboard_observations():
    timeline = HumanInputTimeline()
    timeline.activate()
    for group, pose in enumerate(POSES):
        start = float(group + 1)
        key, pressed = (("Left", True), ("Left", False), ("Right", True))[group]
        timeline.record_key(key, pressed, start)
        for repeat in range(REPEATS):
            sample = timeline.sample(start + (repeat + 1) / 8, *pose)
            label = _teach_sample_label(sample, None, (devices.SOURCE_KEYBOARD,), (), 0, False, 0)
            yield sample, label


def continuous_label(session, history, sample):
    control = session.last_control_value
    if control is None:
        return None
    sources, active = _control_contributor_sources(session.last_control_values)
    at = sample.timestamp
    _record_teach_input_evidence(history, session, at, control, sources, active, has_control=True)
    value, sources, active = history.at_snapshot(at)
    # Each probe samples a held value after its transition, never across a reversal.
    return _teach_sample_label(sample, value, sources, active, *history.teach_evidence_between(at, at))


def continuous_observations(session, set_value, *, keyboard_on_right=False):
    timeline = HumanInputTimeline()
    timeline.activate()
    history = devices.TimedControlHistory()
    for group, pose in enumerate(POSES):
        start = float(group + 1)
        set_value(group)
        if keyboard_on_right and group == 2:
            timeline.record_key("Right", True, start)
        for repeat in range(REPEATS):
            sample = timeline.sample(start + (repeat + 1) / 8, *pose)
            yield sample, continuous_label(session, history, sample)


class DeviceLearningRoundTripTests(unittest.TestCase):
    def assert_roundtrip(self, observations, actions, categories, overall_category, *, predictions=None):
        expected_labels = tuple((action, category) for action, category in
                                zip(actions, categories, strict=True) for _ in range(REPEATS))
        self.assertEqual(len(observations), PlayStyle.MIN_SAMPLES)
        round_capture = _SupplementRound(1, 0)
        for (sample, label), expected in zip(observations, expected_labels, strict=True):
            self.assertEqual(label, expected)
            self.assertIs(type(label[0]), type(expected[0]))
            round_capture.append(sample.timestamp, sample.dx, sample.dy, *label)

        empty = RoundState(0, PlayStyle(), None, ())
        plan = prepare_round_append(empty, round_capture.outcome("complete"), temporal_choice=False)
        state = commit_round_append(empty, plan).state
        sources = tuple(item.source_category for item in state.examples)
        self.assertEqual(sources, tuple(category for _, category in expected_labels))
        self.assertEqual(aggregate_source_categories(sources), overall_category)

        preview = prepare_package_preview(
            state.play_style, source_category=overall_category, consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        self.assertEqual(preview.manifest["version"], 5)
        restored = load_learning_project_bytes(preview.data)
        self.assertIsInstance(restored, LearningPackage)
        self.assertEqual(restored.package_version, 5)
        self.assertEqual(restored.sample_sources, sources)
        self.assertEqual(restored.source_category, overall_category)
        self.assertIsNone(restored.temporal_model)
        self.assertEqual(restored.trained_samples(), state.play_style.trained_samples())
        self.assertEqual(
            tuple(type(row[3]) for row in restored.trained_samples()),
            tuple(type(action) for action, _ in expected_labels),
        )

        if predictions is None:
            predictions = actions
        for policy in (state.play_style, restored.model):
            for pose, expected in zip(POSES, predictions, strict=True):
                self.assertEqual(policy.predict_supported_with_reason(*pose), (expected, "supported"))
                action = resolve_imitation_action(policy, *pose)
                self.assertIs(type(action), type(expected))
                self.assertEqual(action, expected)
            self.assertEqual(policy.predict_supported_with_reason(*UNSEEN_POSE), (None, "insufficient_support"))
            with self.assertRaises(UnsupportedImitationAction):
                resolve_imitation_action(policy, *UNSEEN_POSE)

    def test_keyboard_roundtrip_preserves_discrete_values(self):
        self.assert_roundtrip(tuple(keyboard_observations()), (-1, 0, 1),
                              ("manual_keyboard",) * 3, "manual_keyboard")

    def pointer_observations(self, setting, native_source, pressure, *, keyboard_on_right=False):
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(SyntheticSlot()))
        self.addCleanup(session.stop)
        selected = (setting, devices.SOURCE_KEYBOARD) if keyboard_on_right else (setting,)
        session.configure(selected)
        session.poll(focused=True, paddle_x=240, canvas_width=480)

        def set_pointer(group):
            session.receive_pointer(devices.PointerInput(
                native_source, 1, (120, 240, 360)[group], 100, True, pressure=pressure,
            ))
            self.assertEqual(session.last_control_sources, frozenset((setting,)))

        return tuple(continuous_observations(session, set_pointer, keyboard_on_right=keyboard_on_right))

    def test_pointer_settings_roundtrip_preserves_fraction_and_neutral(self):
        for setting, native_source, pressure in POINTER_SETTINGS:
            with self.subTest(setting=setting):
                magnitude = 0.5 if pressure is None else 0.25
                self.assert_roundtrip(self.pointer_observations(setting, native_source, pressure),
                                      (-magnitude, 0.0, magnitude), ("manual_pointer",) * 3, "manual_pointer")

    def test_joystick_settings_roundtrip_through_both_injected_adapters(self):
        self.assertEqual(set(devices.SUPPORTED_SOURCES), {
            devices.SOURCE_KEYBOARD, *(setting for setting, _, _ in POINTER_SETTINGS), *devices.JOYSTICK_SOURCES,
        })
        for setting in devices.JOYSTICK_SOURCES:
            base = devices.JoystickBinding(setting)
            # Keep the setting's polarity but choose exact binary fractions for this fixture.
            calibration = replace(base.calibration, center=16384, maximum=32768, deadzone=0.0)
            binding = replace(base, calibration=calibration, left_button=None, right_button=None, use_pov=False)
            if calibration.unipolar:
                raw_values, actions = (0, 8192, 24576), (0.0, 0.25, 0.75)
            else:
                raw_values, actions = (8192, 16384, 24576), (-0.5, 0.0, 0.5)
            for backend in (devices.WinMMJoystickBackend, LinuxJoystickBackend):
                with self.subTest(setting=setting, backend=backend.__name__):
                    slot = SyntheticSlot()
                    session = devices.InputDeviceSession(joystick_backend=backend(slot))
                    self.addCleanup(session.stop)
                    session.configure((setting,), {setting: binding})

                    def set_axis(group):
                        slot.reading = devices.JoystickReading((raw_values[group], 0, 0, 0, 0, 0), 0)
                        session.poll(focused=True)
                        self.assertEqual(session.last_control_sources, frozenset((setting,)))

                    rows = tuple(continuous_observations(session, set_axis))
                    self.assert_roundtrip(rows, actions, ("manual_game_controller",) * 3, "manual_game_controller")

    def test_mixed_rows_keep_their_sources_and_missing_pointer_is_not_neutral(self):
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(SyntheticSlot()))
        self.addCleanup(session.stop)
        session.configure((devices.SOURCE_SHARED_POINTER,))
        self.assertEqual(session.poll(focused=True, paddle_x=240, canvas_width=480), 0.0)
        timeline = HumanInputTimeline()
        timeline.activate()
        sample = timeline.sample(1.0, *POSES[1])
        self.assertIsNone(continuous_label(session, devices.TimedControlHistory(), sample))

        keyboard = tuple(keyboard_observations())
        pointer = self.pointer_observations(devices.SOURCE_SHARED_POINTER, "mouse", None, keyboard_on_right=True)
        self.assert_roundtrip(keyboard[:REPEATS] + pointer[REPEATS:], (-1, 0.0, 0.5),
                              ("manual_keyboard", "manual_pointer", "mixed"), "mixed",
                              predictions=(-1.0, 0.0, 0.5))


if __name__ == "__main__":
    unittest.main()
