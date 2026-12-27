"""Offline tests for the read-only joystick diagnostic."""

from pathlib import Path
import sys
from threading import Event, Lock
import unittest
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices import joystick_check
from shadowplayer_worker.devices.input_devices import AxisCalibration, JoystickBinding, JoystickReading, POV_CENTERED


class JoystickCheckTests(unittest.TestCase):
    def setUp(self):
        slot = patch.object(joystick_check, "_CHECK_SLOT", Lock())
        slot.start()
        self.addCleanup(slot.stop)

    def test_unknown_and_unobserved_never_become_neutral_or_released(self):
        binding = JoystickBinding("Game controller", left_button=2, right_button=3)
        unknown = joystick_check.describe_reading(binding, JoystickReading((32767,) * 6, 1 << 2))
        self.assertEqual(unknown.axis_state, "unknown")
        self.assertIsNone(unknown.raw)
        self.assertIsNone(unknown.calibrated)
        self.assertEqual(unknown.left, (2, "unknown"))
        self.assertEqual(unknown.right, (3, "unknown"))

        unavailable = joystick_check.describe_reading(
            binding, JoystickReading((0,) * 6, 0, axis_available=(False,) * 6,
                                     observed_buttons=frozenset(), pov_available=False),
        )
        self.assertEqual(unavailable.axis_state, "unobserved")
        self.assertEqual(unavailable.left, (2, "unobserved"))
        self.assertEqual(unavailable.pov_state, "unobserved")
        self.assertIsNone(unavailable.calibrated)

    def test_measured_neutral_and_opposing_confirmed_components(self):
        binding = JoystickBinding("Game controller", slot=2, calibration=AxisCalibration(),
                                  left_button=0, right_button=1)
        neutral = joystick_check.describe_reading(
            binding, JoystickReading((32767,) * 6, 0, POV_CENTERED, (True,) * 6, frozenset((0, 1))),
        )
        self.assertEqual((neutral.slot, neutral.raw, neutral.calibrated), (2, 32767, 0.0))
        self.assertEqual(neutral.left, (0, "released"))
        self.assertEqual(neutral.pov_state, "neutral")
        self.assertFalse(neutral.conflict)

        opposed = joystick_check.describe_reading(
            binding, JoystickReading((65535,) * 6, 1, 27000, (True,) * 6, frozenset((0, 1))),
        )
        self.assertEqual((opposed.raw, opposed.calibrated), (65535, 1.0))
        self.assertEqual(opposed.left, (0, "pressed"))
        self.assertEqual((opposed.pov_state, opposed.pov), ("measured", 27000))
        self.assertTrue(opposed.conflict)

    def result(self, run):
        with run._state:
            self.assertTrue(run._state.wait_for(lambda: run._result is not None, timeout=1))
        return run.take_result()

    def test_explicit_requests_poll_only_one_slot_at_the_bounded_rate(self):
        clock = [5.0]
        backend = Mock()
        closed = Event()
        backend.close.side_effect = closed.set
        backend.poll.return_value = (
            {3: JoystickReading((32767,) * 6, 0, axis_available=(True,) * 6)},
            {3: "connected"},
        )
        factory = Mock(return_value=backend)
        run = joystick_check.JoystickCheck(JoystickBinding("Flight stick", slot=3), factory, clock=lambda: clock[0])
        self.addCleanup(run.stop)
        self.assertFalse(run.request_reading())
        self.assertTrue(run.start())
        factory.assert_not_called()
        self.assertTrue(run.request_reading())
        self.assertEqual(self.result(run)[0], "reading")
        backend.poll.assert_called_once_with((3,), enabled=True, focused=True)
        clock[0] = 5.099
        self.assertFalse(run.request_reading())
        clock[0] = 5.1
        self.assertTrue(run.request_reading())
        self.assertEqual(self.result(run)[0], "reading")
        self.assertEqual(backend.poll.call_count, 2)
        clock[0] = 20.0
        self.assertTrue(run.expired)
        self.assertFalse(run.request_reading())
        run.stop()
        self.assertTrue(closed.wait(1))
        self.assertIsNone(run.take_result())
        self.assertFalse(run.start())

    def test_stop_discards_a_late_native_result_and_holds_slot_until_close(self):
        entered, release, closed = Event(), Event(), Event()
        backend = Mock()
        backend.close.side_effect = closed.set
        binding = JoystickBinding("Game controller")

        def blocked_poll(*_args, **_kwargs):
            entered.set()
            release.wait(1)
            return {0: JoystickReading((32767,) * 6, 0)}, {0: "connected"}

        backend.poll.side_effect = blocked_poll
        run = joystick_check.JoystickCheck(binding, lambda: backend)
        self.addCleanup(release.set)
        self.addCleanup(run.stop)
        self.assertTrue(run.start())
        self.assertTrue(run.request_reading())
        self.assertTrue(entered.wait(1))
        run.stop()
        self.assertIsNone(run.take_result())
        self.assertFalse(run.request_reading())
        second_factory = Mock()
        second = joystick_check.JoystickCheck(binding, second_factory)
        self.assertFalse(second.start())
        second_factory.assert_not_called()
        release.set()
        self.assertTrue(closed.wait(1))
        self.assertIsNone(run.take_result())
        backend.close.assert_called_once_with()

    def test_disconnect_produces_no_value_and_closes_backend(self):
        closed = Event()
        backend = Mock()
        backend.close.side_effect = closed.set
        backend.poll.return_value = ({0: None}, {0: "disconnected"})
        run = joystick_check.JoystickCheck(JoystickBinding("Game controller"), lambda: backend)
        self.addCleanup(run.stop)
        self.assertTrue(run.start())
        self.assertTrue(run.request_reading())
        self.assertEqual(self.result(run), ("unavailable", None))
        self.assertTrue(closed.wait(1))
        self.assertFalse(run.request_reading())


# Signature: OpenAI-Codex_SourceCode04
