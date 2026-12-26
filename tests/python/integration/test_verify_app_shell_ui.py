"""Exercise hosted shell deadlines without Tk, sleeping, or a real clock. OpenAI-Codex_SourceCode03."""

from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify_app_shell_ui import _CheckFailure, _DriverPhase, _UiBudget


class TestUiBudget(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.budget = _UiBudget(clock=lambda: self.now)

    def advance(self, seconds):
        self.now += seconds

    def assert_timeout(self, error, phase, code):
        self.assertEqual((error.stage, error.code), (phase.value, code))
        self.assertGreater(error.line, 0)

    def test_completed_phases_can_take_more_than_twenty_seconds_in_total(self):
        self.advance(1)
        self.budget.enter(_DriverPhase.HOME_STEPS)
        self.advance(12)
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        self.advance(16)
        self.budget.enter(_DriverPhase.UPDATE_REFUSAL)
        self.advance(8)
        self.budget.check()
        self.assertEqual(self.budget.remaining_ms(), 12_000)

    def test_late_phase_completion_cannot_replace_the_expired_phase(self):
        self.budget.enter(_DriverPhase.PROVIDER_DIALOG)
        self.advance(19.5)
        self.assertEqual(self.budget.remaining_ms(), 500)
        self.assertIsNone(self.budget.expired())
        self.advance(0.5)
        with self.assertRaises(_CheckFailure) as error:
            self.budget.enter(_DriverPhase.LEARNING_DATA)
        self.assert_timeout(error.exception, _DriverPhase.PROVIDER_DIALOG, "UI_PHASE_TIMEOUT")
        self.assertIs(self.budget.phase, _DriverPhase.PROVIDER_DIALOG)
        self.assertEqual(self.budget.remaining_ms(), 0)

    def test_phase_changes_do_not_extend_total_deadline(self):
        for phase in (
            _DriverPhase.HOME, _DriverPhase.SETTINGS_LAYOUT, _DriverPhase.UPDATE_REFUSAL,
            _DriverPhase.MONITOR, _DriverPhase.TEACH,
        ):
            self.advance(17)
            self.budget.enter(phase)
        self.assertEqual(self.budget.remaining_ms(), 5000)
        self.advance(5)
        with self.assertRaises(_CheckFailure) as error:
            self.budget.check()
        self.assert_timeout(error.exception, _DriverPhase.TEACH, "UI_TOTAL_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
